from vpn_bot.bot.handlers.admin import _order_id_for_rejection_text


def test_order_id_for_rejection_text_parses_reject_command():
    assert _order_id_for_rejection_text("Reject Order 12") == 12
    assert _order_id_for_rejection_text("reject order 9") == 9


def test_order_id_for_rejection_text_rejects_other_text():
    assert _order_id_for_rejection_text("Reject Order") is None
    assert _order_id_for_rejection_text("Reject Order abc") is None
