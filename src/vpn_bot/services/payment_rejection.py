from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from vpn_bot.db.models import OrderRecord
from vpn_bot.repositories import VpnBotRepository


async def reject_order_payment(
    session_factory: async_sessionmaker[AsyncSession],
    order_id: int,
    notes: str | None = None,
) -> OrderRecord:
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        order = await repo.get_order(order_id)
        if order is None:
            raise KeyError(f"Unknown order id: {order_id}")
        return await repo.mark_order_rejected(order, notes=notes)
