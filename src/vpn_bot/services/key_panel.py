"""All network work runs outside database transactions."""

import math
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy import select

from vpn_bot.db.models import NodeAccessRecord
from vpn_bot.db.models import SubscriptionRecord as Sub
from vpn_bot.domain.enums import SubscriptionStatus
from vpn_bot.domain.models import Subscription
from vpn_bot.integrations.factory import build_provisioner
from vpn_bot.integrations.three_x_ui.keys import identifier, millis, uri_identity
from vpn_bot.services.key_views import GB, identities
from vpn_bot.services.plans import find_plan


def expected_limit(sub):
    if sub.traffic_limit_bytes is not None:
        return sub.traffic_limit_bytes
    # Historical records used this alias and some were created with the trial
    # quota. Resolve it to the canonical catalog plan for panel reconciliation.
    quota = find_plan(sub.plan_code).quota_gb if sub.plan_code == "premium_30d_50gb" else sub.quota_gb
    return quota * GB


@asynccontextmanager
async def panel(settings):
    provider = build_provisioner(settings)
    try:
        yield provider
    finally:
        if hasattr(provider, "close"):
            await provider.close()


async def registered(session, except_id=None):
    """Include legacy inline links as well as provisioned nodes."""
    known: set[str | None] = set()
    for key_id, link in await session.execute(select(Sub.id, Sub.subscription_link)):
        if key_id != except_id:
            known.update(uri_identity(uri) for uri in (link or "").splitlines())
    for key_id, remote, uri in await session.execute(
        select(NodeAccessRecord.subscription_id, NodeAccessRecord.remote_client_id, NodeAccessRecord.config_uri)
    ):
        if key_id != except_id:
            known.update((identifier(remote), uri_identity(uri or "")))
    known.discard(None)
    return known


def from_millis(value):
    return datetime.fromtimestamp(value / 1000, UTC).replace(tzinfo=None)


def traffic(clients):
    limits = {c.limit for c in clients}
    if len(limits) != 1 or any(
        type(c.traffic.get(k)) is not int or c.traffic[k] < 0 for c in clients for k in ("up", "down")
    ):
        raise ValueError("Usage unavailable")
    up = sum(c.traffic["up"] for c in clients)
    down = sum(c.traffic["down"] for c in clients)
    limit = limits.pop()
    latest = max(c.traffic.get("lastOnline") or 0 for c in clients)
    # The legacy integer counters remain usable by the existing lifecycle jobs.
    return dict(
        upload_bytes=up,
        download_bytes=down,
        usage_at=datetime.utcnow(),
        used_gb=(up + down) // GB,
        last_online=from_millis(latest) if latest > 0 else None,
        traffic_limit_bytes=limit,
        quota_gb=math.ceil(limit / GB),
    )


async def provision(settings, sub):
    # A null legacy traffic_limit_bytes means the plan quota is the intended
    # panel limit.  Keep the conversion in one place so panel reads and writes
    # cannot silently disagree about GB versus bytes.
    limit = expected_limit(sub)
    request = Subscription(
        customer_id=sub.customer_id,
        plan_code=sub.plan_code,
        status=SubscriptionStatus.ACTIVE,
        quota_gb=sub.quota_gb,
        duration_days=sub.duration_days,
        expires_at=sub.expires_at,
        provisioning_seed=sub.provision_seed,
    )
    tags = settings.default_node_codes or ["demo-1"]
    if len(set(tags)) != len(tags):
        raise ValueError("Repeated inbound")
    async with panel(settings) as provider:
        if settings.provisioner == "3xui":
            # Prove the read-back route is available before adding any clients.
            await provider.key_clients()
        raw = await provider.provision_subscription(request)
        configs = raw.splitlines()
        if len(configs) != len(tags) or not all(urlsplit(uri).netloc for uri in configs):
            raise ValueError("Incomplete client response")
        if settings.provisioner == "3xui":
            inventory = await provider.key_clients()
            ids = {uri_identity(uri) for uri in configs}
            if len(ids) != len(tags) or not all(ids):
                raise ValueError("Invalid clients")
            for identity in ids:
                c = inventory[identity]
                if not c.enabled or c.limit != limit or c.expiry != millis(sub.expires_at):
                    raise ValueError("Verify client configuration")
        return list(zip(tags, configs, strict=True))


async def synchronize(settings, sub, nodes, action, changes, telegram_id):
    ids = identities(sub, nodes)
    async with panel(settings) as provider:
        if settings.provisioner == "mock":
            if action == "usage":
                return traffic(await provider.usage(list(ids)))
            if action == "revoke":
                await provider.set_subscription_enabled(list(ids), False)
            else:
                await provider.renew_subscription(
                    list(ids), changes.get("quota_gb", sub.quota_gb), changes.get("duration_days", sub.duration_days)
                )
                if action == "renew":
                    await provider.set_subscription_enabled(list(ids), True)
            return {}
        if not ids or any(
            not (identifier(n.remote_client_id) or uri_identity(n.config_uri or ""))
            or (n.remote_client_id and n.config_uri and identifier(n.remote_client_id) != uri_identity(n.config_uri))
            for n in nodes
        ):
            raise ValueError("Missing or inconsistent client identifiers")
        inline = {uri_identity(line) for line in (sub.subscription_link or "").splitlines()} - {None}
        node_ids = {identifier(n.remote_client_id) or uri_identity(n.config_uri or "") for n in nodes}
        if inline and node_ids and inline != node_ids:
            raise ValueError("Inline and stored node identities disagree")
        inventory = await provider.key_clients()
        clients = [inventory[key] for key in sorted(ids)]
        if any(c.telegram_id not in (0, telegram_id) for c in clients):
            raise ValueError("Customer mismatch")
        if action == "usage":
            limit = expected_limit(sub)
            if any(c.limit != limit for c in clients):
                # Refresh is also the safe reconciliation point for legacy
                # keys. Preserve usage while restoring the plan limit.
                await provider.update_keys(clients, limit=limit)
                inventory = await provider.key_clients()
                clients = [inventory[key] for key in sorted(ids)]
                if any(c.limit != limit for c in clients):
                    raise ValueError("Panel limit update not verified")
            return traffic(clients)
        if (
            "quota_gb" in changes
            and changes["quota_gb"]
            and any(
                c.traffic.get("up", 0) + c.traffic.get("down", 0) >= changes["traffic_limit_bytes"] for c in clients
            )
        ):
            raise ValueError("Insufficient traffic")
        if action == "renew":
            if any(c.expiry > millis(changes["expires_at"]) for c in clients):
                raise ValueError("Renewal would shorten panel access")
            if "traffic_limit_bytes" in changes and any(
                c.limit != (sub.traffic_limit_bytes if sub.traffic_limit_bytes is not None else sub.quota_gb * GB)
                for c in clients
            ):
                raise ValueError("Refresh the current limit before renewing")
        await provider.update_keys(
            clients,
            enabled={"renew": True, "revoke": False}.get(action),
            expiry=changes.get("expires_at"),
            limit=changes.get("traffic_limit_bytes"),
        )
        return {}
