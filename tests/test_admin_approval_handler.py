from vpn_bot.bot.handlers.admin import _order_id_for_approval_text


def test_order_id_for_approval_text_parses_admin_approval_command():
    assert _order_id_for_approval_text("Approve Order 12") == 12
    assert _order_id_for_approval_text("approve order 9") == 9


def test_order_id_for_approval_text_rejects_other_text():
    assert _order_id_for_approval_text("Pending Payments") is None
    assert _order_id_for_approval_text("Approve Order abc") is None
