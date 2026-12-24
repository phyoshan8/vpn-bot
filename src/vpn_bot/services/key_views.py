"""Safe projections only. Subscription and node records remain the sole source of key material."""

import re
from datetime import datetime

from sqlalchemy import exists, select

from vpn_bot.bot.display import trial, yangon
from vpn_bot.db.models import CustomerRecord, KeyAudit, NodeAccessRecord, OrderRecord, PlanRecord
from vpn_bot.db.models import SubscriptionRecord as Sub
from vpn_bot.integrations.three_x_ui.keys import identifier, uri_identity

GB = 1024**3
SENSITIVE = re.compile(
    r"(?i)://|/sub/|[0-9a-f]{8}(?:-?[0-9a-f]{4}){3}-?[0-9a-f]{12}|[\w-]{32,}|\d{6,}:[\w-]{15,}"
    r"|(?:password|secret|token|authorization|api[_-]?key)\s*[:=]|bearer\s+"
)


class KeyErrorResponse(Exception):
    def __init__(self, message, status=400):
        self.message = message
        self.status = status


def safe(value):
    return "[redacted]" if value and SENSITIVE.search(value) else value


def mask(identity):
    return identity[:4] + "…" + identity[-4:]


def timestamp(dt):
    return yangon(dt).isoformat() if dt else None


def identities(sub, nodes):
    ids = set()
    for node in nodes:
        for value in (identifier(node.remote_client_id), uri_identity(node.config_uri or "")):
            if value:
                ids.add(value)
    for link in (sub.subscription_link or "").splitlines():
        if value := uri_identity(link):
            ids.add(value)
    return ids


def source_of(sub, linked, plan):
    if sub.source:
        return sub.source
    if not linked:
        return "orphan"
    return "trial" if (plan and plan.is_trial) or trial(sub.plan_code or "") or sub.status == "trial" else "order"


def snapshot(sub, source):
    # Never serialize a model, a node record or the provisioning seed into the audit.
    return dict(
        source=source,
        plan_code=safe(sub.plan_code),
        plan_name=safe(sub.plan_name),
        expires_at=timestamp(sub.expires_at),
        quota_gb=sub.quota_gb,
        limit_bytes=sub.traffic_limit_bytes,
        note=safe(sub.note),
        status=sub.status,
        used_gb=sub.used_gb,
        upload=sub.upload_bytes,
        download=sub.download_bytes,
        refreshed=timestamp(sub.usage_at),
        last_online=timestamp(sub.last_online),
        revoked_at=timestamp(sub.revoked_at),
        last_resent_at=timestamp(sub.last_resent_at),
        sync=sub.key_sync,
    )


def public_customer(customer):
    if not customer:
        return None
    return dict(
        id=customer.id,
        display_name=safe(customer.display_name),
        username=safe(customer.username),
        telegram_user_id=customer.telegram_user_id,
    )


def key_view(sub, source, customer, nodes, plan, now):
    row = snapshot(sub, source)
    limit = sub.traffic_limit_bytes
    if limit is None and sub.quota_gb:
        limit = sub.quota_gb * GB
    used = sub.upload_bytes + sub.download_bytes if sub.usage_at else sub.used_gb * GB if sub.used_gb else None
    status = sub.status
    if sub.revoked_at:
        status = "revoked"
    elif status in ("active", "trial", "suspended"):
        if not sub.expires_at or sub.expires_at <= now:
            status = "expired"
        elif status == "suspended" or sub.exhausted:
            status = "suspended"
        else:
            status = "active"
    row.update(
        id=sub.id,
        stored_expiry=sub.expires_at.isoformat(" ") if sub.expires_at else None,
        customer=public_customer(customer),
        status=status,
        plan_name=row["plan_name"] or (safe(plan.name_en) if plan else None),
        masked=sorted(mask(identity) for identity in identities(sub, nodes)),
        used=used,
        limit_bytes=limit,
        remaining=max(0, limit - used) if limit and used is not None else None,
    )
    return row


def linked_order():
    return exists().where(OrderRecord.subscription_id == Sub.id)


async def node_rows(session, sub_id):
    return list(await session.scalars(select(NodeAccessRecord).where(NodeAccessRecord.subscription_id == sub_id)))


async def key_page(session, *, page=1, q="", source="", status="", customer_id=None, sort="soonest"):
    if (
        source not in {"", "manual", "orphan", "trial", "order"}
        or status not in {"", "active", "expired", "revoked", "suspended", "pending", "failed"}
        or sort not in {"soonest", "latest"}
        or page < 1
        or len(q) > 100
    ):
        raise KeyErrorResponse("Invalid key filters.")
    plans = list(await session.scalars(select(PlanRecord).order_by(PlanRecord.sort_order)))
    catalog = {p.code: p for p in plans}
    query = (
        select(Sub, CustomerRecord, linked_order().label("linked"))
        .outerjoin(CustomerRecord, CustomerRecord.id == Sub.customer_id)
        .order_by(Sub.expires_at.asc() if sort == "soonest" else Sub.expires_at.desc(), Sub.id)
    )
    if customer_id:
        query = query.where(Sub.customer_id == customer_id)
    result = await session.stream(query.execution_options(yield_per=200))
    items = []
    total = 0
    now = datetime.utcnow()
    term = q.strip().casefold()
    async for batch in result.partitions(200):
        nodes: dict[int, list[NodeAccessRecord]] = {sub.id: [] for sub, _, _ in batch}
        for node in await session.scalars(select(NodeAccessRecord).where(NodeAccessRecord.subscription_id.in_(nodes))):
            nodes[node.subscription_id].append(node)
        for sub, c, linked in batch:
            plan = catalog.get(sub.plan_code)
            kind = source_of(sub, linked, plan)
            if source and kind != source:
                continue
            row = key_view(sub, kind, c, nodes[sub.id], plan, now)
            if status and row["status"] != status:
                continue
            fields = [*row["masked"]]
            if c:
                fields.extend([c.display_name, "@" + (c.username or ""), str(c.telegram_user_id)])
            if term and term.removeprefix("#") != str(sub.id) and not any(term in f.casefold() for f in fields):
                continue
            if (page - 1) * 20 <= total < page * 20:
                items.append(row)
            total += 1
    return dict(
        ok=True,
        keys=items,
        page=page,
        pages=(total + 19) // 20,
        total=total,
        plans=[
            dict(code=p.code, name=safe(p.name_en), days=p.duration_days, gb=p.quota_gb, trial=p.is_trial)
            for p in plans
            if p.enabled and safe(p.code) == p.code
        ],
    )


async def key_history(session):
    rows = await session.scalars(select(KeyAudit).order_by(KeyAudit.id.desc()).limit(30))
    return [
        dict(
            id=r.id,
            admin=r.admin_id,
            at=timestamp(r.created_at),
            action=r.action,
            subscription_id=r.subscription_id,
            customer_id=r.customer_id,
            outcome=r.outcome,
            before=r.before,
            after=r.after,
        )
        for r in rows
    ]
