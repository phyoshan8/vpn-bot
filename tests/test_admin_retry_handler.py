from vpn_bot.bot.handlers.admin import _order_id_for_retry_text


def test_order_id_for_retry_text_parses_retry_command():
    assert _order_id_for_retry_text("Retry Provisioning 12") == 12
    assert _order_id_for_retry_text("retry provisioning 9") == 9


def test_order_id_for_retry_text_rejects_other_text():
    assert _order_id_for_retry_text("Retry Provisioning") is None
    assert _order_id_for_retry_text("Retry Provisioning abc") is None
