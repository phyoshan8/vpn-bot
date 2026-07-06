from __future__ import annotations

from datetime import datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from vpn_bot.db.models import SubscriptionRecord
from vpn_bot.domain.enums import SubscriptionStatus
from vpn_bot.domain.models import Subscription


def evaluate_subscription_notifications(subscription: Subscription, now: datetime) -> list[str]:
    events: list[str] = []
    if subscription.should_warn_expiry(now):
        events.append("warn_expiry")
    if subscription.should_warn_quota():
        events.append("warn_quota")
    if subscription.hard_limit_reached(now):
        events.append("suspend")
    return events


async def apply_hard_limit_suspensions(
    session_factory: async_sessionmaker[AsyncSession],
    now: datetime,
) -> list[int]:
    async with session_factory() as session:
        result = await session.execute(
            select(SubscriptionRecord)
            .where(SubscriptionRecord.status == SubscriptionStatus.ACTIVE.value)
            .where(
                or_(
                    SubscriptionRecord.expires_at <= now,
                    SubscriptionRecord.used_gb >= SubscriptionRecord.quota_gb,
                )
            )
            .order_by(SubscriptionRecord.id.asc())
        )
        subscriptions = list(result.scalars().all())
        for subscription in subscriptions:
            subscription.status = SubscriptionStatus.SUSPENDED.value
        await session.commit()
        return [subscription.id for subscription in subscriptions]
