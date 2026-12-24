from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from vpn_bot.db.models import OrderRecord
from vpn_bot.db.session import write
from vpn_bot.domain.order_lifecycle import payable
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
    return await open_checkout(session_factory, customer.id, plan_code)


async def open_checkout(
    session_factory: async_sessionmaker[AsyncSession],
    customer_id: int,
    plan_code: str,
    subscription_id: int | None = None,
) -> OrderRecord:
    """Resume the same unsubmitted purchase or renewal on repeated taps."""

    async def reserve(session):
        repo = VpnBotRepository(session)
        latest = await repo.latest_checkout(customer_id)
        operation = "renew" if subscription_id is not None else "new"
        if (
            latest
            and latest.plan_code == plan_code
            and latest.operation == operation
            and latest.subscription_id == subscription_id
            and payable(latest)
        ):
            return latest
        order = repo.add_pending_order(customer_id, plan_code, "renewal" if subscription_id is not None else None)
        order.operation = operation
        order.subscription_id = subscription_id
        return order

    return await write(session_factory, reserve)
