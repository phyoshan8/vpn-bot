from datetime import datetime

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from vpn_bot.db.base import Base
from vpn_bot.domain.enums import SubscriptionStatus
from vpn_bot.domain.models import PLAN_80
from vpn_bot.repositories import VpnBotRepository
from vpn_bot.services.subscriptions import build_subscription


async def _session_factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/status-test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False), engine


async def test_update_active_subscription_status_for_telegram_user(tmp_path):
    session_factory, engine = await _session_factory(tmp_path)
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        customer = await repo.get_or_create_customer(telegram_user_id=1001, display_name="Shann")
        await repo.create_subscription(
            build_subscription(
                customer_id=customer.id,
                plan=PLAN_80,
                now=datetime(2026, 1, 1, 12, 0, 0),
                subscription_link="mock-subscription://customer-1/30d_80gb",
            )
        )

        suspended = await repo.update_subscription_status_for_telegram_user(
            telegram_user_id=1001,
            status=SubscriptionStatus.SUSPENDED,
        )
        assert suspended is not None
        suspended_status = suspended.status

        reactivated = await repo.update_subscription_status_for_telegram_user(
            telegram_user_id=1001,
            status=SubscriptionStatus.ACTIVE,
        )
        assert reactivated is not None
        reactivated_status = reactivated.status

    assert suspended_status == SubscriptionStatus.SUSPENDED.value
    assert reactivated_status == SubscriptionStatus.ACTIVE.value

    await engine.dispose()
