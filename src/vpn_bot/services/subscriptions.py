from __future__ import annotations

from datetime import datetime, timedelta

from vpn_bot.domain.enums import SubscriptionStatus
from vpn_bot.domain.models import Plan, Subscription


def build_subscription(customer_id: int, plan: Plan, now: datetime, subscription_link: str = "") -> Subscription:
    return Subscription(
        customer_id=customer_id,
        plan_code=plan.code,
        status=SubscriptionStatus.TRIAL if plan.is_trial else SubscriptionStatus.ACTIVE,
        quota_gb=plan.quota_gb,
        duration_days=plan.duration_days,
        expires_at=now + timedelta(days=plan.duration_days),
        used_gb=0,
        subscription_link=subscription_link,
    )


def extend_subscription(subscription: Subscription, plan: Plan, now: datetime) -> Subscription:
    base = subscription.expires_at if subscription.expires_at > now else now
    subscription.expires_at = base + timedelta(days=plan.duration_days)
    subscription.quota_gb += plan.quota_gb
    subscription.status = SubscriptionStatus.ACTIVE
    return subscription
