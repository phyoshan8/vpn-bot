from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.types import CallbackQuery, Message

from vpn_bot.bot.display import order_text
from vpn_bot.bot.handlers.customer import router
from vpn_bot.bot.handlers.history import is_history, my_orders
from vpn_bot.bot.router import build_router
from vpn_bot.db.models import OrderRecord, SubscriptionRecord
from vpn_bot.repositories import VpnBotRepository


@pytest.fixture
def telegram(monkeypatch):
    bot = Bot("123456:fixture")
    sent = AsyncMock()
    ack = AsyncMock()
    monkeypatch.setattr(Message, "answer", sent)
    monkeypatch.setattr(CallbackQuery, "answer", ack)
    user = dict(id=7, first_name="Test", is_bot=False)

    def message(text):
        return Message.model_validate(
            {"message_id": 1, "date": 1, "from": user, "chat": {"type": "private", "id": 7}, "text": text},
            context={"bot": bot},
        )

    def callback(data):
        return CallbackQuery.model_validate(
            {"id": "q", "from": user, "chat_instance": "abc", "message": message("menu"), "data": data},
            context={"bot": bot},
        )

    return SimpleNamespace(message=message, callback=callback, bot=bot, sent=sent, ack=ack)


@pytest.mark.parametrize("text", ["Account", "👤 My Account", "🪪 Account", "👤 အကောင့်", "👤 ကျွန်ုပ်၏ အကောင့်", "/account"])
async def test_keyboard_and_legacy_labels(store, telegram, text):
    await router.message.trigger(telegram.message(text), bot=telegram.bot)
    assert "No subscription" in telegram.sent.await_args.args[0]
    assert "menu:plans" in str(telegram.sent.await_args.kwargs["reply_markup"])


async def seed(store, status="active", days=2, code="premium_30d_50gb", payment="approved"):
    async with store() as s:
        customer = await VpnBotRepository(s).get_customer_by_telegram_user_id(7)
        sub = SubscriptionRecord(
            customer_id=customer.id,
            plan_code=code,
            status=status,
            expires_at=datetime.utcnow() + timedelta(days=days),
            quota_gb=50,
            duration_days=30,
        access_token="fixture",
        subscription_link="https://admin.test/sub/fixture",
        )
        s.add(sub)
        await s.flush()
        order = OrderRecord(
            id=20,
            customer_id=customer.id,
            subscription_id=sub.id,
            plan_code=code,
            order_status="rejected",
            payment_status=payment,
            provisioning_status="provisioned",
            delivery_status="delivered",
        )
        s.add(order)
        await s.commit()
        return order, sub


@pytest.mark.parametrize("data", ["account", "my_account", "menu:account", "account:view"])
async def test_inline_account(store, telegram, data, monkeypatch):
    monkeypatch.setenv("VPN_BOT_SUBSCRIPTION_BASE_URL", "https://vpn.test")
    await seed(store)
    await router.callback_query.trigger(telegram.callback(data), bot=telegram.bot)
    telegram.ack.assert_awaited_once()
    text = telegram.sent.await_args.args[0]
    assert "Premium · 30 days · 50 GB" in text and "left" in text and "premium_" not in text
    rows = telegram.sent.await_args.kwargs["reply_markup"].inline_keyboard
    assert rows[0][0].copy_text.text == "https://vpn.test/sub/fixture"
    assert {"menu:renew", "menu:plans", "my_orders", "menu:support", "menu:back"} <= {
        b.callback_data for r in rows for b in r
    }


@pytest.mark.parametrize("status,days", [("trial", -1), ("expired", 1)])
async def test_expired_trial_order_20(store, telegram, status, days):
    order, sub = await seed(store, status, days, "trial_5gb_3d")
    await my_orders(telegram.message("My Orders"))
    text = telegram.sent.await_args.args[0]
    assert "#20 " in text and "Free trial · 3 days · 5 GB" in text and "Payment rejected" in text
    assert "Expired on" not in text
    assert all(word not in text for word in ("trial_", "approved", "provisioned", "delivered"))
    assert "ငွေပေးချေမှု ငြင်းပယ်ထားသည်" in order_text(order, sub, "my")
    assert "အခမဲ့စမ်းသပ်ခွင့်" in order_text(order, sub, "my")
    await router.callback_query.trigger(telegram.callback("account"), bot=telegram.bot)
    assert "Expired" in telegram.sent.await_args.args[0]


@pytest.mark.parametrize(
    "text",
    [
        "🧾 ကျွန်ုပ်၏အော်ဒါများ",
        "🧾 My Orders",
        "📦 My Orders",
        "ကျွန်ုပ်၏ အော်ဒါများ",
        "အော်ဒါများ",
        "/orders",
        "/myorders",
    ],
)
def test_reply_keyboard_my_orders_labels_are_handled(text):
    assert is_history(text)


def test_fallback_is_after_customer_routers():
    root = build_router()
    assert not root.message.handlers
    assert root.sub_routers[-1].name == "fallback"


async def test_stale_preparing_is_not_presented_as_preparing(store, telegram):
    order, sub = await seed(store, "active", 2)
    order.created_at = datetime.utcnow() - timedelta(days=30)
    order.provisioning_status = "not_started"
    order.delivery_status = "pending"
    async with store() as session:
        session.add(order)
        await session.commit()
    assert "Payment rejected" in order_text(order, sub, "en")
    assert "test.invalid" not in str(telegram.sent.await_args)
    assert "menu:renew" not in str(telegram.sent.await_args)


async def test_explicit_rejection_precedes_expiry(store):
    order, sub = await seed(store, days=-1, payment="rejected")
    text = order_text(order, sub, "en")
    assert "Payment rejected" in text and "Expired" not in text


async def test_failed_ack_and_database_error_still_reply(store, telegram, monkeypatch):
    telegram.ack.side_effect = TimeoutError()
    monkeypatch.setattr(
        VpnBotRepository, "get_latest_subscription_for_telegram_user", AsyncMock(side_effect=TimeoutError())
    )
    await router.callback_query.trigger(telegram.callback("account"), bot=telegram.bot)
    assert "try again" in telegram.sent.await_args.args[0]


@pytest.mark.parametrize("action", ["menu:back", "menu:support", "menu:plans", "menu:renew"])
async def test_account_navigation_targets(store, telegram, action):
    from vpn_bot.services.plans import find_plan

    await seed(store)
    await router.callback_query.trigger(telegram.callback(action), bot=telegram.bot)
    telegram.ack.assert_awaited_once()
    telegram.sent.assert_awaited_once()
    if action == "menu:renew":
        async with store() as session:
            renewal = await VpnBotRepository(session).get_latest_order_for_telegram_user(7)
            assert renewal.operation == "renew"
            assert find_plan(renewal.plan_code) is find_plan("30d_50gb")


async def test_translated_history_and_account(store, telegram):
    await seed(store)
    async with store() as session:
        await VpnBotRepository(session).set_customer_locale(7, "my")
    await router.callback_query.trigger(telegram.callback("account"), bot=telegram.bot)
    await my_orders(telegram.message("🧾 ကျွန်ုပ်၏အော်ဒါများ"))
    for call in telegram.sent.await_args_list:
        assert "ပရီမီယံ" in call.args[0] and "ရက်" in call.args[0] and "premium_" not in call.args[0]
