from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from vpn_bot.db.models import OrderRecord
from vpn_bot.repositories import VpnBotRepository
from vpn_bot.services.plans import find_plan


async def create_purchase_order(
    session_factory: async_sessionmaker[AsyncSession],
    telegram_user_id: int,
    display_name: str,
    plan_code: str,
    username: str | None = None,
    default_locale: str = "my",
) -> OrderRecord:
    find_plan(plan_code)
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        customer = await repo.get_or_create_customer(
            telegram_user_id=telegram_user_id,
            display_name=display_name,
            username=username,
            default_locale=default_locale,
        )
        return await repo.create_order(customer_id=customer.id, plan_code=plan_code)
