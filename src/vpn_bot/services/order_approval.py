from __future__ import annotations

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from vpn_bot.db.models import OrderRecord
from vpn_bot.domain.enums import OrderStatus, PaymentStatus, ProvisioningStatus
from vpn_bot.domain.models import Order
from vpn_bot.repositories import VpnBotRepository
from vpn_bot.services.plans import find_plan
from vpn_bot.services.provisioning import ThreeXUIProvisioner, execute_provisioning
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
    provisioner: ThreeXUIProvisioner,
    now: datetime,
) -> OrderRecord:
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        order_record = await repo.get_order(order_id)
        if order_record is None:
            raise KeyError(f"Unknown order id: {order_id}")

        plan = find_plan(order_record.plan_code)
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

        await repo.create_subscription(subscription)
        return await repo.mark_order_provisioned(order_record)
