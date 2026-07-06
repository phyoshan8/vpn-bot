from datetime import datetime
from types import SimpleNamespace

from vpn_bot.bot.handlers.customer import _format_account_text


def test_format_account_text_includes_usage_expiry_and_link():
    subscription = SimpleNamespace(
        plan_code="30d_80gb",
        quota_gb=80,
        used_gb=10,
        expires_at=datetime(2026, 1, 31, 12, 0, 0),
        subscription_link="mock-subscription://customer-1/30d_80gb",
    )

    text = _format_account_text(subscription)

    assert "Plan: 30d_80gb" in text
    assert "Usage: 10 / 80 GB" in text
    assert "Expires: 2026-01-31" in text
    assert "mock-subscription://customer-1/30d_80gb" in text


def test_format_account_text_handles_missing_subscription():
    assert _format_account_text(None) == "No active subscription found. Use View Plans to start a purchase."
