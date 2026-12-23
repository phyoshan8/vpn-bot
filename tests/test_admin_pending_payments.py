from types import SimpleNamespace

from vpn_bot.bot.handlers.admin import _format_pending_payment_orders


def test_format_pending_payment_orders_lists_order_customer_and_plan():
    orders = [
        SimpleNamespace(id=1, customer_id=10, plan_code="30d_80gb"),
        SimpleNamespace(id=2, customer_id=11, plan_code="30d_120gb"),
    ]

    text = _format_pending_payment_orders(orders)

    assert "Pending payment review:" in text
    assert "#1" in text
    assert "customer 10" in text
    assert "30 Days / 80 GB" in text
    assert "0 MMK" in text
    assert "#2" in text
    assert "customer 11" in text
    assert "30 Days / 120 GB" in text


def test_format_pending_payment_orders_handles_empty_queue():
    assert _format_pending_payment_orders([]) == "No pending payments right now."
