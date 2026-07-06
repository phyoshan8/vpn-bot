from types import SimpleNamespace

from vpn_bot.bot.handlers.admin import _format_subscription_status_update, _status_update_for_text
from vpn_bot.domain.enums import SubscriptionStatus


def test_status_update_for_text_parses_suspend_and_reactivate_commands():
    assert _status_update_for_text("Suspend Customer 1001") == (1001, SubscriptionStatus.SUSPENDED)
    assert _status_update_for_text("reactivate customer 1001") == (1001, SubscriptionStatus.ACTIVE)


def test_status_update_for_text_rejects_other_text():
    assert _status_update_for_text("Retry Provisioning") is None
    assert _status_update_for_text("Suspend Customer abc") is None


def test_format_subscription_status_update():
    subscription = SimpleNamespace(plan_code="30d_80gb", status="suspended")

    text = _format_subscription_status_update(1001, subscription)

    assert "Customer 1001" in text
    assert "30d_80gb" in text
    assert "suspended" in text


def test_format_subscription_status_update_handles_missing_subscription():
    assert _format_subscription_status_update(1001, None) == "No subscription found for customer 1001."
