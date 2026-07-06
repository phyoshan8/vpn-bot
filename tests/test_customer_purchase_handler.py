from vpn_bot.bot.handlers.customer import _plan_code_for_purchase_text


def test_plan_code_for_purchase_text_maps_paid_plan_buttons():
    assert _plan_code_for_purchase_text("Buy 80 GB") == "30d_80gb"
    assert _plan_code_for_purchase_text("Buy 120 GB") == "30d_120gb"


def test_plan_code_for_purchase_text_rejects_non_purchase_text():
    assert _plan_code_for_purchase_text("View Plans") is None
