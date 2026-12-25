"""Admin key commands. Claim once, run remote work once, then finalize in a short transaction."""

import asyncio
import hashlib
import math
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from time import monotonic
from uuid import uuid4

from sqlalchemy import func, select

from vpn_bot.config import canonical_subscription_link
from vpn_bot.db.models import CustomerRecord, KeyAudit, MessageExclusion, NodeAccessRecord, PlanRecord
from vpn_bot.db.models import SubscriptionRecord as Sub
from vpn_bot.db.session import make_session_factory, write
from vpn_bot.integrations.three_x_ui.keys import uri_identity
from vpn_bot.services.customer_segments import utc
from vpn_bot.services.key_panel import from_millis, panel, provision, registered, synchronize
from vpn_bot.services.key_views import (
    GB,
    KeyErrorResponse,
    identities,
    key_view,
    linked_order,
    mask,
    node_rows,
    public_customer,
    safe,
    snapshot,
    source_of,
    timestamp,
)

FIELDS = {
    "create": {"plan", "custom", "days", "expiry", "gb", "note"},
    "import": {"ref", "note"},
    "link": {"id", "plan", "custom", "gb", "note"},
    "edit": {"id", "plan", "custom", "gb", "note"},
    "renew": {"id", "days", "expiry", "gb", "add_gb"},
    "revoke": {"id"},
    "resend": {"id"},
    "usage": {"id"},
    "retry": {"id"},
}


def require(condition, message="Invalid key request.", status=400):
    if not condition:
        raise KeyErrorResponse(message, status)


def positive(value):
    return type(value) is int and 0 < value < 2**63


def clean(value, limit):
    require(
        isinstance(value, str)
        and len(value) <= limit
        and value == safe(value)
        and all(c.isprintable() or c == "\n" for c in value),
        "Use plain text without credentials or links.",
    )
    return value.strip()


def changes_for_date(body, sub, now):
    require(("days" in body) != ("expiry" in body), "Specify days or a UTC expiry.")
    start = max(now, sub.expires_at) if sub else now
    if "days" in body:
        days = body["days"]
        require(positive(days) and days <= 3650, "Choose 1 to 3650 days.")
        expiry = start + timedelta(days=days)
    else:
        require(isinstance(body["expiry"], str))
        expiry = utc(body["expiry"])
        require(
            expiry and start < expiry <= now + timedelta(days=3650),
            "Expiry must extend access and be within ten years.",
        )
        days = math.ceil((expiry - start) / timedelta(days=1))
    return dict(expires_at=expiry, duration_days=days)


async def metadata(session, body, sub, action, now):
    changes = {}
    if action in ("create", "renew"):
        changes.update(changes_for_date(body, sub, now))
    if "note" in body:
        changes["note"] = clean(body["note"], 500)
    if "plan" in body or action == "create":
        code = body.get("plan")
        require(isinstance(code, str) and code and len(code) <= 50 and safe(code) == code, "Select a valid plan.")
        if code == "custom":
            name = clean(body.get("custom"), 120)
            require(name, "Enter a custom plan name.")
        else:
            plan = await session.scalar(select(PlanRecord).where(PlanRecord.code == code, PlanRecord.enabled.is_(True)))
            require(plan and safe(plan.name_en) == plan.name_en, "Plan unavailable.")
            name = plan.name_en
        changes.update(plan_code=code, plan_name=name)
    require("custom" not in body or body.get("plan") == "custom")
    if "gb" in body or "add_gb" in body or action == "create":
        require(not ("gb" in body and "add_gb" in body))
        gb = body.get("gb")
        if "add_gb" in body:
            require(
                positive(body["add_gb"]) and sub.quota_gb > 0 and sub.traffic_limit_bytes in (None, sub.quota_gb * GB),
                "Set an absolute limit for this key.",
            )
            gb = sub.quota_gb + body["add_gb"]
        require(type(gb) is int and 0 <= gb <= 1000000, "Traffic must be 0–1000000 whole GB.")
        require(not sub or not gb or gb > sub.used_gb, "New limit must exceed recorded usage.")
        changes.update(quota_gb=gb, traffic_limit_bytes=gb * GB)
    if action == "renew":
        require(
            "quota_gb" in changes or not sub.exhausted,
            "Increase the exhausted traffic limit before reactivating.",
        )
        changes.update(status="active", disable_reason=None, revoked_at=None, revoked_by=None, cycle=sub.cycle + 1)
    return changes


@dataclass(repr=False)
class Draft:
    admin: int
    action: str
    owner: int
    telegram_id: int
    sub_id: int | None
    version: datetime | None
    changes: dict
    remote: object = None


class KeyService:
    def __init__(self, settings, messenger):
        self.settings = settings
        self.factory = make_session_factory(settings)
        self.messenger = messenger
        self.cache = {}

    def remember(self, value):
        now = monotonic()
        self.cache = {k: v for k, v in self.cache.items() if v[0] > now}
        if len(self.cache) >= 512:
            self.cache.pop(next(iter(self.cache)))
        key = secrets.token_urlsafe(24)
        self.cache[key] = (now + 300, value)
        return key

    def recall(self, key):
        require(isinstance(key, str) and len(key) == 32)
        expires, value = self.cache.get(key, (0, None))
        require(expires > monotonic(), "Selection expired. Preview again.", 409)
        return value

    async def discover(self, admin, body):
        require(set(body) == {"customer_id"} and positive(body["customer_id"]))
        async with self.factory() as session:
            owner = await session.get(CustomerRecord, body["customer_id"])
            if not owner or owner.telegram_user_id <= 0:
                raise KeyErrorResponse("Customer unavailable.", 404)
            known = await registered(session)
        async with panel(self.settings) as provider:
            inventory = await provider.key_clients()
        rows = []
        for identity, remote in inventory.items():
            if identity in known or remote.telegram_id != owner.telegram_user_id or remote.expiry <= 0:
                continue
            rows.append(
                dict(
                    masked=mask(identity),
                    expires_at=timestamp(from_millis(remote.expiry)),
                    limit_bytes=remote.limit,
                    enabled=remote.enabled,
                    ref=self.remember((admin, owner.id, remote)),
                )
            )
        return dict(ok=True, clients=rows)

    async def preview(self, admin, body):
        action = body.get("action")
        require(
            isinstance(action, str) and action in FIELDS and set(body) <= FIELDS[action] | {"action", "customer_id"}
        )
        require(positive(body.get("customer_id")))
        now = datetime.utcnow().replace(microsecond=0)
        sub = None
        remote = None
        current = None
        async with self.factory() as session:
            owner = await session.get(CustomerRecord, body["customer_id"])
            if not owner:
                raise KeyErrorResponse("Customer unavailable.", 404)
            if action not in ("create", "import"):
                require(positive(body.get("id")))
                sub = await session.get(Sub, body["id"])
                if not sub or sub.customer_id != owner.id:
                    raise KeyErrorResponse("Key does not belong to this customer.", 409)
                require(not sub.key_sync or sub.key_sync.startswith("failed:"), "Operation pending. Check audit.", 409)
                require(
                    (action == "retry") == (sub.status == "failed") and sub.status != "pending",
                    "Check provisioning first.",
                )
                plan = await session.scalar(select(PlanRecord).where(PlanRecord.code == sub.plan_code))
                linked = await session.scalar(select(linked_order()).select_from(Sub).where(Sub.id == sub.id))
                source = source_of(sub, linked, plan)
                nodes = await node_rows(session, sub.id)
                current = key_view(sub, source, owner, nodes, plan, now)
                if action == "link":
                    require(source == "orphan", "Only unadopted keys without an order can be linked.")
                if action == "edit":
                    require(
                        source == "manual" or set(body) == {"id", "action", "customer_id", "note"},
                        "Adopt an orphan first. Order and trial plans are locked.",
                    )
                if action == "revoke":
                    require(not sub.revoked_at, "Already revoked.")
                if action == "resend":
                    require(
                        current["status"] == "active" and sub.subscription_link and not sub.key_sync,
                        "Only active, synchronized keys can be resent.",
                    )
                    require(
                        owner.telegram_user_id > 0 and not await session.get(MessageExclusion, owner.id),
                        "Customer blocked, opted out or unreachable.",
                        409,
                    )
            changes = await metadata(session, body, sub, action, now)
            if action in ("create", "import", "link"):
                changes.update(source="manual", created_by_admin=admin)
            if action == "edit":
                require(changes, "Choose a change.")
            if action == "revoke":
                changes.update(status="revoked", revoked_by=admin, disable_reason="revoked")
            if action == "import":
                value = self.recall(body.get("ref"))
                require(isinstance(value, tuple) and value[:2] == (admin, owner.id))
                remote = value[2]
                require(remote.telegram_id == owner.telegram_user_id)
                changes.update(
                    plan_code="",
                    expires_at=from_millis(remote.expiry),
                    duration_days=0,
                    quota_gb=math.ceil(remote.limit / GB),
                    traffic_limit_bytes=remote.limit,
                    status="active" if remote.enabled else "suspended",
                )
            if action == "retry" and sub:
                require(sub.expires_at > now and sub.provision_seed, "Provisioning can no longer be retried.")
            draft = Draft(
                admin,
                action,
                owner.id,
                owner.telegram_user_id,
                sub.id if sub else None,
                sub.updated_at if sub else None,
                changes,
                remote,
            )
            proposed = {key: timestamp(val) if isinstance(val, datetime) else val for key, val in changes.items()}
            if action == "import":
                proposed["already_expired"] = changes["expires_at"] <= now
            return dict(
                ok=True,
                confirmation=self.remember(draft),
                mock=self.settings.provisioner == "mock",
                action=action,
                customer=public_customer(owner),
                current=current,
                changes=proposed,
                masked=mask(remote.identity) if remote else None,
            )

    async def confirm(self, admin, body):
        require(
            set(body) == {"confirmation", "confirmed"} and body["confirmed"] is True, "Explicit confirmation required."
        )
        key = body["confirmation"]
        require(isinstance(key, str) and key.isascii() and len(key) == 32)
        operation = hashlib.sha256(f"{admin}:{key}".encode()).hexdigest()

        async def claim(session):
            existing = await session.scalar(select(KeyAudit).where(KeyAudit.operation_id == operation))
            if existing:
                return existing, None
            draft = self.recall(key)
            require(isinstance(draft, Draft) and draft.admin == admin, "Preview again.", 409)
            return await self.claim(session, draft, operation)

        audit, work = await write(self.factory, claim)
        self.cache.pop(key, None)
        if work:
            audit = await self.execute(audit, *work)
        return dict(ok=True, id=audit.subscription_id, audit_id=audit.id, outcome=audit.outcome)

    async def claim(self, session, draft, operation):
        owner = await session.get(CustomerRecord, draft.owner)
        require(owner and owner.telegram_user_id == draft.telegram_id, "Customer changed. Preview again.", 409)
        now = datetime.utcnow()
        action = draft.action
        changes = draft.changes.copy()
        if action in ("create", "resend", "retry", "import"):
            count = await session.scalar(
                select(func.count())
                .select_from(KeyAudit)
                .where(
                    KeyAudit.admin_id == draft.admin,
                    KeyAudit.action.in_(["create", "resend", "retry", "import"]),
                    KeyAudit.created_at > now - timedelta(minutes=1),
                )
            )
            require(count < 5, "Five creations, imports or resends per minute.", 429)
        if action in ("create", "renew"):
            require(changes["expires_at"] > now, "Expiry passed. Preview again.", 409)
        if action == "import":
            require(draft.remote.identity not in await registered(session), "Already linked.", 409)
        if action in ("create", "import"):
            sub = Sub(customer_id=owner.id, **changes)
            sub.status = "pending"
            if action == "create":
                sub.provision_seed = str(uuid4())
            session.add(sub)
            await session.flush()
            before = {}
            nodes = []
        else:
            sub = await session.get(Sub, draft.sub_id, with_for_update=True)
            require(
                sub and sub.customer_id == owner.id and sub.updated_at == draft.version,
                "Key changed. Preview again.",
                409,
            )
            linked = await session.scalar(select(linked_order()).select_from(Sub).where(Sub.id == sub.id))
            plan = await session.scalar(select(PlanRecord).where(PlanRecord.code == sub.plan_code))
            source = source_of(sub, linked, plan)
            require(action != "link" or source == "orphan", "Already linked.", 409)
            before = snapshot(sub, source)
            nodes = await node_rows(session, sub.id)
            if action == "resend":
                require(
                    sub.expires_at > now and not await session.get(MessageExclusion, owner.id),
                    "Customer excluded or key expired.",
                    409,
                )
            if action in ("revoke", "renew", "usage", "resend") or "quota_gb" in changes:
                require(
                    not identities(sub, nodes).intersection(await registered(session, sub.id)),
                    "Conflicting key ownership. Review first.",
                    409,
                )
        audit = KeyAudit(
            operation_id=operation,
            admin_id=draft.admin,
            action=action,
            subscription_id=sub.id,
            customer_id=owner.id,
            outcome="pending",
            before=before,
            after={},
        )
        session.add(audit)
        if action in ("edit", "link") and "quota_gb" not in changes:
            for k, v in changes.items():
                setattr(sub, k, v)
            audit.outcome = "complete"
            audit.after = snapshot(sub, sub.source or before["source"])
            return audit, None
        sub.key_sync = "pending:" + action
        return audit, (draft, sub, nodes)

    async def execute(self, audit, draft, sub, nodes):
        action = draft.action
        changes = draft.changes.copy()
        configs = []
        outcome = "complete"
        try:
            async with asyncio.timeout(120):
                if action in ("create", "retry"):
                    configs = await provision(self.settings, sub)
                    changes["status"] = "active"
                elif action == "import":
                    async with panel(self.settings) as provider:
                        client = (await provider.key_clients())[draft.remote.identity]
                        require(
                            (client.telegram_id, client.inbound, client.expiry, client.limit, client.enabled)
                            == (
                                draft.telegram_id,
                                draft.remote.inbound,
                                draft.remote.expiry,
                                draft.remote.limit,
                                draft.remote.enabled,
                            )
                        )
                        configs = [(str(client.inbound), await provider.import_link(client))]
                elif action == "resend":
                    async with self.messenger.delivery_lock:
                        await asyncio.sleep(max(0, self.messenger.cooldown - monotonic()))
                        async with self.factory() as session:
                            owner = await session.get(CustomerRecord, draft.owner)
                            current = await session.get(Sub, sub.id)
                            link = canonical_subscription_link(
                                current.subscription_link,
                                self.settings.subscription_base_url,
                                current.access_token,
                            )
                            if link != current.subscription_link:
                                current.subscription_link = link
                            require(
                                owner
                                and current
                                and owner.telegram_user_id == draft.telegram_id
                                and current.customer_id == owner.id
                                and current.expires_at > datetime.utcnow()
                                and current.status in ("active", "trial")
                                and current.subscription_link == link
                                and not current.revoked_at
                                and not await session.get(MessageExclusion, draft.owner)
                            )
                        status, _, _ = await self.messenger.send_text(draft.telegram_id, link)
                    if status != "delivered":
                        outcome = status
                    else:
                        changes["last_resent_at"] = datetime.utcnow()
                else:
                    changes.update(await synchronize(self.settings, sub, nodes, action, changes, draft.telegram_id))
                    if action == "revoke":
                        changes["revoked_at"] = datetime.utcnow()
        except Exception:
            outcome = "unavailable" if action == "usage" else "failed"

        async def finish(session):
            record = await session.get(Sub, sub.id, with_for_update=True)
            entry = await session.get(KeyAudit, audit.id)
            require(record.key_sync == "pending:" + action and entry.outcome == "pending", "Review pending audit.", 409)
            entry.outcome = outcome
            record.key_sync = entry.before.get("sync") if action == "usage" else None
            if outcome == "complete":
                if configs:
                    if action == "import":
                        require(draft.remote.identity not in await registered(session, sub.id), "Review import.", 409)
                    self.store_configs(session, record, configs, changes["status"])
                for k, v in changes.items():
                    setattr(record, k, v)
                if action in ("renew", "revoke"):
                    for node in await node_rows(session, record.id):
                        node.enabled = action == "renew"
            elif outcome == "blocked" and not await session.get(MessageExclusion, draft.owner):
                session.add(MessageExclusion(customer_id=draft.owner, reason="unreachable"))
            elif action not in ("resend", "usage"):
                record.key_sync = "failed:" + action
                if action in ("create", "retry", "import"):
                    record.status = "failed"
            entry.after = snapshot(record, record.source or entry.before["source"])
            return entry

        return await write(self.factory, finish)

    def store_configs(self, session, record, configs, status):
        record.subscription_link = "\n".join(uri for _, uri in configs)
        if self.settings.subscription_base_url.startswith("https://"):
            record.access_token = secrets.token_urlsafe(32)
            record.subscription_link = f"{self.settings.subscription_base_url.rstrip('/')}/sub/{record.access_token}"
        for tag, uri in configs:
            session.add(
                NodeAccessRecord(
                    subscription_id=record.id,
                    node_code=tag,
                    remote_client_id=uri_identity(uri),
                    config_uri=uri,
                    enabled=status == "active",
                )
            )
