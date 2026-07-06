from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from vpn_bot.db.base import Base
from vpn_bot.domain.enums import SubscriptionStatus
from vpn_bot.domain.models import PLAN_80, Subscription
from vpn_bot.jobs.subscription_jobs import apply_hard_limit_suspensions
from vpn_bot.repositories import VpnBotRepository


async def _session_factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/suspension-job-test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False), engine


async def test_apply_hard_limit_suspensions_suspends_expired_and_over_quota_subscriptions(tmp_path):
    now = datetime(2026, 1, 31, 12, 0, 0)
    session_factory, engine = await _session_factory(tmp_path)
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        expired_customer = await repo.get_or_create_customer(telegram_user_id=1001, display_name="Expired")
        quota_customer = await repo.get_or_create_customer(telegram_user_id=1002, display_name="Quota")
        healthy_customer = await repo.get_or_create_customer(telegram_user_id=1003, display_name="Healthy")

        expired = await repo.create_subscription(
            Subscription(
                customer_id=expired_customer.id,
                plan_code=PLAN_80.code,
                status=SubscriptionStatus.ACTIVE,
                quota_gb=80,
                duration_days=30,
                used_gb=10,
                expires_at=now - timedelta(minutes=1),
                subscription_link="expired-link",
            )
        )
        over_quota = await repo.create_subscription(
            Subscription(
                customer_id=quota_customer.id,
                plan_code=PLAN_80.code,
                status=SubscriptionStatus.ACTIVE,
                quota_gb=80,
                duration_days=30,
                used_gb=80,
                expires_at=now + timedelta(days=1),
                subscription_link="quota-link",
            )
        )
        healthy = await repo.create_subscription(
            Subscription(
                customer_id=healthy_customer.id,
                plan_code=PLAN_80.code,
                status=SubscriptionStatus.ACTIVE,
                quota_gb=80,
                duration_days=30,
                used_gb=10,
                expires_at=now + timedelta(days=1),
                subscription_link="healthy-link",
            )
        )

    suspended_ids = await apply_hard_limit_suspensions(session_factory, now)

    async with session_factory() as session:
        refreshed_expired = await session.get(type(expired), expired.id)
        refreshed_over_quota = await session.get(type(over_quota), over_quota.id)
        refreshed_healthy = await session.get(type(healthy), healthy.id)

    assert suspended_ids == [expired.id, over_quota.id]
    assert refreshed_expired.status == SubscriptionStatus.SUSPENDED.value
    assert refreshed_over_quota.status == SubscriptionStatus.SUSPENDED.value
    assert refreshed_healthy.status == SubscriptionStatus.ACTIVE.value

    await engine.dispose()
