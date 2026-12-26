from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from vpn_bot.bot.handlers.admin import handle_admin
from vpn_bot.bot.handlers.customer import handle_payment_method, handle_plan_choice, show_methods
from vpn_bot.bot.handlers.history import is_history, my_orders, order_page
from vpn_bot.bot.keyboards import dashboard_keyboard, main_menu
from vpn_bot.db.models import OrderRecord, PaymentMethodRecord
from vpn_bot.repositories import VpnBotRepository
from vpn_bot.services.payments import available


def event(data="", uid=7):
    return SimpleNamespace(
        id="callback",
        data=data,
        from_user=SimpleNamespace(id=uid, full_name="test", username=None),
        answer=AsyncMock(),
        message=SimpleNamespace(answer=AsyncMock(), edit_text=AsyncMock()),
        bot=SimpleNamespace(send_message=AsyncMock(return_value=SimpleNamespace(message_id=1))),
    )


def method(number="000TEST"):
    return PaymentMethodRecord(
        code="fixture", display_name="Test <Pay>", account_name="A & B", account_number=number, enabled=True
    )


@pytest.mark.parametrize(
    "number", ["", "  ", "0000000", "00-00", "[admin to set]", "[ ADMIN  TO SET ]", "Example Account"]
)
def test_placeholder(number):
    assert not available(method(number))


async def test_navigation_and_ownership(store):
    async with store() as s:
        repo = VpnBotRepository(s)
        user = await repo.get_customer_by_telegram_user_id(7)
        order = await repo.create_order(user.id, "30d_50gb")
        m = method()
        s.add(m)
        await s.commit()
    select = f"payment:{order.id}:{m.id}"
    foreign = event(select, 42)
    await handle_payment_method(foreign)
    foreign.message.edit_text.assert_not_called()
    for action in ("change", "back", "cancel"):
        q = event(select)
        await handle_payment_method(q)
        q.answer.assert_awaited_once()
        args = q.message.edit_text.await_args
        assert "A &amp; B" in args.args[0]
        rows = args.kwargs["reply_markup"].inline_keyboard
        assert rows[0][0].text == "Change payment method"
        assert f"pay:{action}:{order.id}" in {b.callback_data for row in rows for b in row}
        nav = event(f"pay:{action}:{order.id}")
        await handle_payment_method(nav)
        nav.message.edit_text.assert_awaited_once()
        if action != "cancel":
            assert nav.message.edit_text.await_args.kwargs["reply_markup"].inline_keyboard[0][0].callback_data == select
    async with store() as s:
        assert (await s.get(OrderRecord, order.id)).order_status == "cancelled"
        assert not await VpnBotRepository(s).list_pending_payment_orders()


async def test_stale_method_and_no_methods(store):
    async with store() as s:
        repo = VpnBotRepository(s)
        user = await repo.get_customer_by_telegram_user_id(7)
        order = await repo.create_order(user.id, "30d_50gb")
        m = method("[admin to set]")
        s.add(m)
        await s.commit()
        assert not await repo.list_payment_methods()
    q = event(f"payment:{order.id}:{m.id}")
    await handle_payment_method(q)
    assert "unavailable" in q.message.answer.await_args.args[0]
    await show_methods(q.message, order.id, [], "en")
    assert "support" in q.message.answer.await_args.args[0]
    assert "[admin to set]" not in str(q.message.answer.await_args_list)


async def test_packages_to_payment_uses_public_base_url_for_miniapp(store, monkeypatch):
    """The Packages menu is text-only; the payment keyboard gets the Mini App."""
    monkeypatch.setenv("VPN_BOT_PUBLIC_BASE_URL", "https://admin-api.example.test/")
    monkeypatch.setenv("VPN_BOT_SUBSCRIPTION_BASE_URL", "https://vpn.example.test/")
    async with store() as session:
        session.add(
            PaymentMethodRecord(
                code="kbzpay", display_name="KBZPay", account_name="Store",
                account_number="000TEST", enabled=True,
            )
        )
        await session.commit()

    query = event("plan:30d_50gb")
    await handle_plan_choice(query)

    markup = query.message.edit_text.await_args.kwargs["reply_markup"]
    miniapp = markup.inline_keyboard[0][0]
    assert miniapp.web_app is not None
    assert miniapp.web_app.url == "https://admin-api.example.test/payment-miniapp/1"
    assert all(button.callback_data != "plan:30d_50gb" for row in markup.inline_keyboard for button in row)


@pytest.mark.parametrize("locale", ["my", "en"])
def test_my_orders_buttons(locale):
    assert any(is_history(button.text) for row in main_menu(locale).keyboard for button in row)
    assert is_history("📦 My Orders") and is_history("My Orders")


async def test_empty_history_and_pages(store):
    q = event("my_orders")
    await my_orders(q)
    assert "no orders" in q.answer.await_args.args[0]
    async with store() as s:
        repo = VpnBotRepository(s)
        user = await repo.get_customer_by_telegram_user_id(7)
        for _ in range(9):
            await repo.create_order(user.id, "30d_50gb")
        other = await repo.get_customer_by_telegram_user_id(42)
        await repo.create_order(other.id, "private")
    q.answer.side_effect = TimeoutError()
    await order_page(q)
    reply = q.message.answer.await_args
    assert "#9 " in reply.args[0] and "private" not in reply.args[0]
    q.data = reply.kwargs["reply_markup"].inline_keyboard[0][0].callback_data
    await order_page(q)
    assert "#1 " in q.message.answer.await_args.args[0]


@pytest.mark.parametrize("failure", [TimeoutError(), RuntimeError()])
async def test_history_fallback(store, monkeypatch, failure):
    monkeypatch.setattr(VpnBotRepository, "customer_orders", AsyncMock(side_effect=failure))
    q = event("orders")
    await order_page(q)
    q.answer.assert_awaited_once()
    assert "try again" in q.message.answer.await_args.args[0]


async def test_blue_dashboard_admin_only(store, monkeypatch):
    monkeypatch.setenv("VPN_BOT_PUBLIC_BASE_URL", "https://test.invalid/")
    q = event(uid=42)
    await handle_admin(q)
    assert q.answer.await_count == 2
    button = q.answer.await_args.kwargs["reply_markup"].inline_keyboard[0][0]
    assert button.web_app.url.startswith("https://test.invalid/admin?v=") and button.style == "primary"
    assert dashboard_keyboard("http://localhost") is None
    denied = event()
    await handle_admin(denied)
    assert "restricted" in denied.answer.await_args.args[0]


async def test_trial_button_retries_same_key(store):
    q = event("plan:trial_5gb_3d")
    q.bot.send_message.side_effect = [TimeoutError(), SimpleNamespace(message_id=2)]
    for _ in range(3):
        await handle_plan_choice(q)
    assert q.bot.send_message.await_count == 2
    assert "already used" in q.message.answer.await_args.args[0]


async def test_account_delivery_tracks_trial(store):
    from vpn_bot.bot.handlers.customer import handle_menu_action
    from vpn_bot.services.fulfillment import reserve_trial

    q = event("plan:trial_5gb_3d")
    q.bot.send_message.side_effect = [TimeoutError(), SimpleNamespace(message_id=20)]
    await handle_plan_choice(q)
    q.text = "👤 My Account"
    await handle_menu_action(q)
    assert q.bot.send_message.await_count == 2
    assert await reserve_trial(store, 7, "trial_5gb_3d", [], "next") is None


async def test_malformed_reply_retries_as_plain_text(store):
    q = event()
    q.answer.side_effect = [ValueError(), None]
    await my_orders(q)
    assert q.answer.await_count == 2
    assert q.answer.await_args.kwargs["parse_mode"] is None
