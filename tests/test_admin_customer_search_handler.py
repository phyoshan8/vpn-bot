from datetime import datetime
from types import SimpleNamespace

from vpn_bot.bot.handlers.admin import _format_customer_search_result, _telegram_id_for_customer_search_text


def test_telegram_id_for_customer_search_text_parses_command():
    assert _telegram_id_for_customer_search_text("Search Customer 1001") == 1001
    assert _telegram_id_for_customer_search_text("search customer 2002") == 2002


def test_telegram_id_for_customer_search_text_rejects_other_text():
    assert _telegram_id_for_customer_search_text("Search Customer") is None
    assert _telegram_id_for_customer_search_text("Search Customer abc") is None


def test_format_customer_search_result_includes_subscription_status():
    customer = SimpleNamespace(id=1, telegram_user_id=1001, display_name="Shann")
    subscription = SimpleNamespace(
        plan_code="30d_80gb",
        quota_gb=80,
        used_gb=10,
        expires_at=datetime(2026, 1, 31, 12, 0, 0),
        subscription_link="mock-subscription://customer-1/30d_80gb",
    )

    text = _format_customer_search_result(customer, subscription)

    assert "Customer: Shann" in text
    assert "Telegram ID: 1001" in text
    assert "Plan: 30d_80gb" in text
    assert "Usage: 10 / 80 GB" in text
    assert "Expires: 2026-01-31" in text


def test_format_customer_search_result_handles_missing_customer():
    assert _format_customer_search_result(None, None) == "Customer not found."
