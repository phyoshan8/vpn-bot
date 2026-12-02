from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from vpn_bot.db.models import OrderRecord
from vpn_bot.domain.enums import OrderStatus, PaymentStatus, ProvisioningStatus
from vpn_bot.domain.models import Order
from vpn_bot.repositories import VpnBotRepository
from vpn_bot.services.node_access import assign_subscription_nodes
from vpn_bot.services.plans import find_plan
from vpn_bot.services.provisioning import Provisioner, execute_provisioning
from vpn_bot.services.subscriptions import build_subscription


def _order_domain_from_record(order: OrderRecord) -> Order:
    return Order(
        customer_id=order.customer_id,
        plan_code=order.plan_code,
        order_status=OrderStatus(order.order_status),
        payment_status=PaymentStatus(order.payment_status),
        provisioning_status=ProvisioningStatus(order.provisioning_status),
        notes=order.notes,
    )


async def approve_order_and_provision(
    session_factory: async_sessionmaker[AsyncSession],
    order_id: int,
    provisioner: Provisioner,
    now: datetime,
    node_codes: list[str] | None = None,
    public_base_url: str | None = None,
) -> OrderRecord:
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        order_record = await repo.get_order(order_id)
        if order_record is None:
            raise KeyError(f"Unknown order id: {order_id}")
        if order_record.provisioning_status == ProvisioningStatus.PROVISIONED.value and order_record.subscription_id:
            return order_record

        order_record.order_status = OrderStatus.PROVISIONING.value
        order_record.provisioning_status = ProvisioningStatus.RETRYING.value
        order_record.approval_started_at = now
        await session.commit()

        plan = find_plan(order_record.plan_code)
        if order_record.operation == "renew" and order_record.subscription_id:
            existing = await repo.get_subscription(order_record.subscription_id)
            if existing is None:
                raise KeyError(f"Unknown subscription id: {order_record.subscription_id}")
            node_access = await repo.list_node_access_for_subscription(existing.id)
            remote_ids = [node.remote_client_id for node in node_access if node.remote_client_id]
            try:
                await provisioner.renew_subscription(remote_ids, plan.quota_gb, plan.duration_days)
            except Exception:
                order_record.provisioning_status = ProvisioningStatus.RETRYING.value
                await session.commit()
                return order_record
            base = existing.expires_at if existing.expires_at > now else now
            existing.expires_at = base + timedelta(days=plan.duration_days)
            existing.quota_gb = plan.quota_gb
            existing.used_gb = 0
            existing.status = "active"
            existing.disable_reason = None
            existing.cycle += 1
            existing.updated_at = now
            order_record.subscription_id = existing.id
            return await repo.mark_order_provisioned(order_record)
        subscription = build_subscription(
            customer_id=order_record.customer_id,
            plan=plan,
            now=now,
        )
        order_domain = _order_domain_from_record(order_record)
        result = await execute_provisioning(order_domain, subscription, provisioner)
        if not result.success:
            order_record.provisioning_status = order_domain.provisioning_status.value
            await session.commit()
            await session.refresh(order_record)
            return order_record

        subscription_record = await repo.create_subscription(subscription)
        raw_configs = [line for line in result.subscription_link.splitlines() if line.strip()]
        if public_base_url and subscription_record.access_token:
            await repo.set_subscription_delivery_link(
                subscription_record,
                f"{public_base_url.rstrip('/')}/sub/{subscription_record.access_token}",
            )
        if node_codes:
            await assign_subscription_nodes(repo, subscription_record.id, node_codes, raw_configs)
        order_record.subscription_id = subscription_record.id
        return await repo.mark_order_provisioned(order_record)
