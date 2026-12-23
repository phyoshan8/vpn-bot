from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from vpn_bot.db.models import OrderRecord


async def reject_order_payment(
    session_factory: async_sessionmaker[AsyncSession],
    order_id: int,
    notes: str | None = None,
) -> OrderRecord:
    from vpn_bot.db.session import write

    async def reject(session):
        order = await session.get(OrderRecord, order_id, with_for_update=True)
        if not order or order.payment_status == "approved" or order.provisioning_status == "provisioned":
            raise KeyError(order_id)
        order.payment_status = "rejected"
        order.order_status = "cancelled"
        if notes:
            order.notes = notes
        return order

    return await write(session_factory, reject)
