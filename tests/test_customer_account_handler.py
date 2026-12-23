from datetime import datetime, timedelta
from types import SimpleNamespace

from vpn_bot.bot.handlers.customer import _format_account_text


def test_format_account_text_includes_usage_expiry_and_link():
    subscription = SimpleNamespace(
        plan_code="30d_80gb",
        quota_gb=80,
        used_gb=10,
        expires_at=datetime.utcnow() + timedelta(days=7),
        status="active",
        subscription_link="mock-subscription://customer-1/link",
    )

    text = _format_account_text(subscription)

    assert "Plan: <b>Premium · 30 days · 80 GB</b>" in text
    assert "Usage: <b>10 / 80 GB</b>" in text
    assert "Expires" in text
    assert "mock-subscription://customer-1/link" in text


def test_format_account_text_handles_missing_subscription():
    assert _format_account_text(None) == "No subscription yet. Tap Buy to choose a plan."
