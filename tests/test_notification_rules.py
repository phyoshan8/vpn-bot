from datetime import datetime, timedelta

from vpn_bot.domain.enums import SubscriptionStatus
from vpn_bot.domain.models import Subscription
from vpn_bot.jobs.subscription_jobs import evaluate_subscription_notifications


def test_warns_before_expiry_and_quota():
    now = datetime(2026, 1, 10, 12, 0, 0)
    subscription = Subscription(
        customer_id=1,
        plan_code="30d_80gb",
        status=SubscriptionStatus.ACTIVE,
        quota_gb=80,
        duration_days=30,
        expires_at=now + timedelta(days=1),
        used_gb=70,
        subscription_link="",
    )
    events = evaluate_subscription_notifications(subscription, now)
    assert "warn_expiry" in events
    assert "warn_quota" in events


def test_suspends_at_hard_limit():
    now = datetime(2026, 1, 10, 12, 0, 0)
    subscription = Subscription(
        customer_id=1,
        plan_code="30d_80gb",
        status=SubscriptionStatus.ACTIVE,
        quota_gb=80,
        duration_days=30,
        expires_at=now - timedelta(minutes=1),
        used_gb=10,
        subscription_link="",
    )
    assert "suspend" in evaluate_subscription_notifications(subscription, now)
