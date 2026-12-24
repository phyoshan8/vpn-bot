from __future__ import annotations

import asyncio
import logging
import secrets
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from vpn_bot.db.models import NodeAccessRecord, OrderRecord, SubscriptionRecord
from vpn_bot.db.session import write
from vpn_bot.repositories import VpnBotRepository
from vpn_bot.services.fulfillment import acquire, locked_order
from vpn_bot.services.plans import find_plan
from vpn_bot.services.provisioning import Provisioner
from vpn_bot.services.subscriptions import build_subscription


async def approve_order_and_provision(
    session_factory: async_sessionmaker[AsyncSession],
    order_id: int,
    provisioner: Provisioner,
    now: datetime,
    node_codes: list[str] | None = None,
    public_base_url: str | None = None,
) -> OrderRecord:
    async def claim(session):
        order, work = await locked_order(session, order_id)
        if (
            order.provisioning_status == "provisioned"
            or order.order_status == "cancelled"
            or order.payment_status == "rejected"
        ):
            return order
        plan = find_plan(order.plan_code)
        if plan.is_trial and not work.trial_key:
            # Never issue an unreserved trial through an old admin action or renewal.
            return order
        if work in session.new and order.approval_started_at and order.provisioning_status == "retrying":
            # Pre-migration attempts have no trustworthy remote identity to reconcile.
            work.lease = "legacy-review"
            logging.warning("Legacy provisioning needs reconciliation order=%s", order_id)
            return order
        if work.lease == "legacy-review":
            return order
        if order.operation == "renew" and work.lease:
            # An interrupted, non-idempotent extension needs manual reconciliation.
            return order
        lease = acquire(work)
        if not lease:
            return order
        remote_ids = []
        if order.operation == "renew":
            existing = await session.get(SubscriptionRecord, order.subscription_id)
            if not existing or existing.customer_id != order.customer_id or existing.revoked_at or existing.key_sync:
                raise KeyError(order.subscription_id)
            nodes = await VpnBotRepository(session).list_node_access_for_subscription(existing.id)
            remote_ids = [node.remote_client_id for node in nodes if node.remote_client_id]
        order.payment_status = "approved"
        order.approved_at = order.approved_at or now
        order.approval_started_at = now
        order.order_status = "provisioning"
        order.provisioning_status = "retrying"
        return order, plan, work.seed, lease, remote_ids

    claimed = await write(session_factory, claim)
    if isinstance(claimed, OrderRecord):
        return claimed
    order, plan, seed, lease, remote_ids = claimed
    renewing = order.operation == "renew"
    subscription = build_subscription(order.customer_id, plan, now)
    subscription.provisioning_seed = seed
    nodes = node_codes or []
    try:
        async with asyncio.timeout(120):
            if renewing:
                await provisioner.renew_subscription(remote_ids, plan.quota_gb, plan.duration_days)
            else:
                if len(set(nodes)) != len(nodes):
                    raise ValueError("Repeated node")
                raw = await provisioner.provision_subscription(subscription)
                configs = [line.strip() for line in raw.splitlines() if line.strip()]
                if not configs or any(not urlsplit(uri).netloc or not urlsplit(uri).scheme for uri in configs):
                    raise ValueError("Invalid key")
                if (plan.is_trial or public_base_url) and nodes and len(configs) != len(nodes):
                    raise ValueError("Incomplete node configuration")
    except Exception as exc:
        logging.warning("Provisioning failed order=%s category=%s", order_id, type(exc).__name__)
        success = False
    else:
        success = True
    finally:
        if hasattr(provisioner, "close"):
            await provisioner.close()

    async def finalize(session):
        current, work = await locked_order(session, order_id)
        if work.lease != lease:
            return current
        if not success:
            if not renewing:
                work.lease = None
            return current
        work.lease = None
        if renewing:
            record = await session.get(SubscriptionRecord, current.subscription_id, with_for_update=True)
            record.expires_at = max(record.expires_at, now) + timedelta(days=plan.duration_days)
            record.quota_gb = plan.quota_gb
            record.used_gb = 0
            record.traffic_limit_bytes = None
            record.upload_bytes = record.download_bytes = record.usage_at = None
            record.cycle += 1
            record.status = "active"
            record.disable_reason = None
        else:
            token = secrets.token_urlsafe(32)
            link = "\n".join(configs)
            if nodes and public_base_url and public_base_url.startswith("https://"):
                link = f"{public_base_url.rstrip('/')}/sub/{token}"
            record = SubscriptionRecord(
                customer_id=current.customer_id,
                plan_code=current.plan_code,
                access_token=token,
                subscription_link=link,
                quota_gb=plan.quota_gb,
                duration_days=plan.duration_days,
                expires_at=subscription.expires_at,
                status=subscription.status.value,
            )
            session.add(record)
            await session.flush()
            for index, node in enumerate(nodes):
                uri = configs[index] if index < len(configs) else None
                session.add(
                    NodeAccessRecord(
                        subscription_id=record.id,
                        node_code=node,
                        config_uri=uri,
                        remote_client_id=urlsplit(uri).username if uri else None,
                    )
                )
        current.subscription_id = record.id
        current.provisioning_status = "provisioned"
        current.order_status = "active"
        current.delivery_status = "pending"
        return current

    return await write(session_factory, finalize)
