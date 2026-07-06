from datetime import datetime, timedelta

from vpn_bot.domain.models import PLAN_80, TRIAL_PLAN
from vpn_bot.services.subscriptions import build_subscription, extend_subscription


def test_build_trial_subscription():
    now = datetime(2026, 1, 1, 12, 0, 0)
    subscription = build_subscription(customer_id=1, plan=TRIAL_PLAN, now=now)
    assert subscription.quota_gb == 5
    assert subscription.duration_days == 3
    assert subscription.expires_at == now + timedelta(days=3)


def test_extend_same_subscription_adds_time_and_quota():
    now = datetime(2026, 1, 1, 12, 0, 0)
    subscription = build_subscription(customer_id=1, plan=PLAN_80, now=now)
    original_expiry = subscription.expires_at
    extend_subscription(subscription, PLAN_80, now)
    assert subscription.expires_at == original_expiry + timedelta(days=30)
    assert subscription.quota_gb == 160
