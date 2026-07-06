from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.db.models import CustomerRecord, OrderRecord
from vpn_bot.domain.enums import OrderStatus, PaymentStatus, ProvisioningStatus


class VpnBotRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_or_create_customer(self, telegram_user_id: int, display_name: str) -> CustomerRecord:
        result = await self.session.execute(
            select(CustomerRecord).where(CustomerRecord.telegram_user_id == telegram_user_id)
        )
        customer = result.scalar_one_or_none()
        if customer is None:
            customer = CustomerRecord(
                telegram_user_id=telegram_user_id,
                display_name=display_name,
                is_admin=False,
            )
            self.session.add(customer)
        else:
            customer.display_name = display_name

        await self.session.commit()
        await self.session.refresh(customer)
        return customer

    async def create_order(self, customer_id: int, plan_code: str, notes: str | None = None) -> OrderRecord:
        order = OrderRecord(
            customer_id=customer_id,
            plan_code=plan_code,
            order_status=OrderStatus.PENDING_PAYMENT.value,
            payment_status=PaymentStatus.PENDING.value,
            provisioning_status=ProvisioningStatus.NOT_STARTED.value,
            notes=notes,
        )
        self.session.add(order)
        await self.session.commit()
        await self.session.refresh(order)
        return order

    async def list_pending_payment_orders(self) -> list[OrderRecord]:
        result = await self.session.execute(
            select(OrderRecord)
            .where(OrderRecord.payment_status == PaymentStatus.PENDING.value)
            .order_by(OrderRecord.created_at.asc(), OrderRecord.id.asc())
        )
        return list(result.scalars().all())
