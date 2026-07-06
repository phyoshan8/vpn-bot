from __future__ import annotations

from datetime import datetime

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
