import asyncio
from datetime import datetime, timedelta
from html import escape
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import EditMessageText
from sqlalchemy import select

from vpn_bot.bot.handlers.admin import handle_pending_payments
from vpn_bot.bot.handlers.customer import (
    handle_payment_method,
    handle_payment_screenshot,
    handle_plan_choice,
    router,
)
from vpn_bot.bot.keyboards import payment_method_button_label
from vpn_bot.db.models import OrderRecord, PaymentMethodRecord
from vpn_bot.repositories import VpnBotRepository

NAMES = ("KBZPay", "Wave Money", "AYA Pay")


@pytest.mark.parametrize(
    ("code", "name", "expected"),
    [("kbzpay", "KBZPay", "🔵 KBZPay"), ("wave", "Wave Money", "🟣 Wave Money"), ("aya_pay", "AYA Pay", "🟠 AYA Pay")],
)
def test_payment_method_button_label_uses_native_markers_without_replacing_configured_name(code, name, expected):
    assert payment_method_button_label(SimpleNamespace(code=code, display_name=name)) == expected
    configured = SimpleNamespace(code="bank", display_name="Configured Bank")
    assert payment_method_button_label(configured) == "Configured Bank"


def event(data="", uid=7):
    return SimpleNamespace(
        data=data,
        from_user=SimpleNamespace(id=uid, full_name="test", username=None),
        answer=AsyncMock(),
        message=SimpleNamespace(answer=AsyncMock(), edit_text=AsyncMock()),
        bot=SimpleNamespace(send_message=AsyncMock()),
    )


@pytest.fixture
async def methods(store):
    async with store() as session:
        rows = []
        for index, name in enumerate((*NAMES, "Disabled", "Removed", "Incomplete", "Demo")):
            method = PaymentMethodRecord(
                code=name.lower(),
                display_name=name,
                account_name=f"{name} & <Co>",
                account_number=f"synthetic-{index}" if name != "Incomplete" else "",
                instructions_en=f"Use <{name}> & check",
                instructions_my=f"{name} ဖြင့် ပေးချေပါ။",
                sort_order=index,
                enabled=name != "Disabled",
                deleted_at=datetime.utcnow() if name == "Removed" else None,
            )
            session.add(method)
            rows.append(method)
        await session.commit()
        return rows


async def orders(store):
    async with store() as session:
        return list(await session.scalars(select(OrderRecord).order_by(OrderRecord.id)))


async def start():
    query = event("plan:30d_50gb")
    await handle_plan_choice(query)
    query.answer.assert_awaited_once()
    return query.message.edit_text.await_args.kwargs["reply_markup"].inline_keyboard


async def tap(data, uid=7):
    query = event(data, uid)
    await handle_payment_method(query)
    query.answer.assert_awaited_once()
    return query.message


def check_details(method, text, copy):
    # Keep account data out of assertion diagnostics.
    if copy.text != method.account_number or f"<code>{escape(method.account_number)}</code>" not in text:
        pytest.fail("The displayed and copied values must match the selected method")


@pytest.mark.parametrize("index", range(len(NAMES)))
@pytest.mark.parametrize("locale", ["my", "en"])
async def test_checkout_inline_methods(store, methods, index, locale):
    async with store() as session:
        repo = VpnBotRepository(session)
        await repo.set_customer_locale(7, locale)
        plan = await repo.get_plan("30d_50gb")
        plan.price_minor = 4567
        plan.name_en = "Premium & <Plus>"
        await session.commit()
    first, second = await asyncio.gather(start(), start())
    assert first == second
    (order,) = await orders(store)
    choices = [row[0] for row in first[:-1] if len(row) == 1]
    assert [b.text for b in choices] == [payment_method_button_label(method) for method in methods[:3]]
    assert [b.callback_data for b in choices] == [f"payment:{order.id}:{m.id}" for m in methods[:3]]
    method = methods[index]
    message = await tap(choices[index].callback_data)
    edit = message.edit_text.await_args
    text = edit.args[0]
    buttons = [b for row in edit.kwargs["reply_markup"].inline_keyboard for b in row]
    assert escape(plan.name_my if locale == "my" else plan.name_en) in text
    assert "4,567 MMK" in text and f"#{order.id}" in text
    assert escape(method.display_name) in text and escape(method.account_name) in text
    assert escape(method.instructions_my if locale == "my" else method.instructions_en) in text
    assert "screenshot" in text
    check_details(method, text, buttons[0].copy_text)
    if locale == "en":
        assert [b.text for b in buttons] == ["Copy account number", "Change payment method", "Back", "Cancel"]
    assert [b.callback_data for b in buttons[1:]] == [
        f"pay:{action}:{order.id}" for action in ("change", "back", "cancel")
    ]
    assert (await orders(store))[0].payment_method_id == method.id


async def test_change_back_resume_cancel(store, methods):
    rows = await start()
    (order,) = await orders(store)
    await tap(rows[0][0].callback_data)
    change = await tap(f"pay:change:{order.id}")
    assert (await orders(store))[0].payment_method_id is None
    changed = change.edit_text.await_args.kwargs["reply_markup"].inline_keyboard
    await tap(changed[1][0].callback_data)
    back = await tap(f"pay:back:{order.id}")
    plans = back.edit_text.await_args.kwargs["reply_markup"].inline_keyboard
    assert plans[0][0].callback_data == changed[1][0].callback_data
    assert any(row[0].callback_data == "plan:30d_50gb" for row in plans)
    resumed = await tap(plans[0][0].callback_data)
    assert methods[1].display_name in resumed.edit_text.await_args.args[0]
    await asyncio.gather(tap(f"pay:cancel:{order.id}"), tap(f"pay:cancel:{order.id}"))
    stale = await tap(rows[0][0].callback_data)
    stale.edit_text.assert_not_called()
    assert "unavailable" in stale.answer.await_args.args[0]
    (saved,) = await orders(store)
    assert saved.id == order.id and saved.order_status == "cancelled" and saved.payment_method_id == methods[1].id


async def test_duplicate_selection_and_proof_are_safe(store, methods):
    rows = await start()
    (order,) = await orders(store)
    data = rows[0][0].callback_data
    await tap(data)
    duplicate = event(data)
    duplicate.message.edit_text.side_effect = TelegramBadRequest(
        method=EditMessageText(text="fixture"), message="Bad Request: message is not modified"
    )
    await router.callback_query.trigger(duplicate, bot=duplicate.bot)
    duplicate.answer.assert_awaited_once()
    duplicate.message.answer.assert_not_called()
    photo = event()
    photo.photo = [SimpleNamespace(file_id="first")]
    await asyncio.gather(handle_payment_screenshot(photo), handle_payment_screenshot(photo))
    photo.bot.send_message.assert_awaited_once()
    notice = photo.bot.send_message.await_args
    assert notice.args[0] == 42 and methods[0].display_name in notice.args[1]
    if methods[0].account_number in notice.args[1]:
        pytest.fail("Unexpected account details in review notification")
    assert notice.kwargs["reply_markup"].inline_keyboard[0][0].callback_data == f"admin:approve:{order.id}"
    admin = event(uid=42)
    await handle_pending_payments(admin)
    assert methods[0].display_name in admin.answer.await_args.args[0]
    photo.photo = [SimpleNamespace(file_id="replacement")]
    await handle_payment_screenshot(photo)
    photo.bot.send_message.assert_awaited_once()
    for stale in (rows[1][0].callback_data, f"pay:change:{order.id}", f"pay:back:{order.id}"):
        (await tap(stale)).edit_text.assert_not_called()
    (saved,) = await orders(store)
    assert saved.payment_status == "under_review" and saved.order_status == "payment_review"
    assert saved.payment_screenshot_file_id == "first" and saved.payment_method_id == methods[0].id
    # Existing cancellation semantics allow withdrawal during review, preserving evidence.
    await tap(f"pay:cancel:{order.id}")
    (saved,) = await orders(store)
    assert saved.order_status == "cancelled" and saved.payment_screenshot_file_id == "first"


@pytest.mark.parametrize("state", ["foreign", "older", "approved", "expired", "timeout", "cancelled", "claimed"])
async def test_stale_checkout_cannot_be_changed(store, methods, state):
    rows = await start()
    (order,) = await orders(store)
    async with store() as session:
        current = await session.get(OrderRecord, order.id)
        if state == "older":
            await VpnBotRepository(session).create_order(order.customer_id, order.plan_code)
        if state == "approved":
            current.payment_status = "approved"  # even with a stale pending order status
        if state in {"expired", "cancelled"}:
            current.order_status = state
        if state == "timeout":
            current.created_at = datetime.utcnow() - timedelta(hours=24)
        if state == "claimed":
            current.approval_started_at = datetime.utcnow()
        await session.commit()
    for data in (rows[0][0].callback_data, *(f"pay:{a}:{order.id}" for a in ("change", "back", "cancel"))):
        message = await tap(data, uid=42 if state == "foreign" else 7)
        message.edit_text.assert_not_called()
        assert "unavailable" in message.answer.await_args.args[0]
    saved = (await orders(store))[0]
    assert saved.order_status == current.order_status and saved.payment_method_id is None


async def test_tampered_and_retired_methods(store, methods):
    await start()
    (order,) = await orders(store)
    async with store() as session:
        (await session.get(PaymentMethodRecord, methods[0].id)).enabled = False
        await session.commit()
    for data in (
        "pay:unknown:1",
        "payment:1",
        "pay:cancel:0",
        "payment:1:-1",
        f"payment:1:{2**63}",
        f"pay:cancel:{2**63}",
        *(f"payment:{order.id}:{m.id}" for m in [methods[0], *methods[3:]]),
    ):
        query = event(data)
        await router.callback_query.trigger(query, bot=query.bot)
        query.answer.assert_awaited_once()
        query.message.edit_text.assert_not_called()
        assert "unavailable" in query.message.answer.await_args.args[0]
    (saved,) = await orders(store)
    assert saved.payment_method_id is None and saved.order_status == "pending_payment"


async def test_no_methods_and_bad_plan(store):
    bad = event("plan:unknown")
    await handle_plan_choice(bad)
    bad.answer.assert_awaited_once()
    assert not await orders(store)
    query = event("plan:30d_50gb")
    await handle_plan_choice(query)
    edit = query.message.edit_text.await_args
    assert "contact support" in edit.args[0]
    assert all(b.callback_data.startswith("pay:") for row in edit.kwargs["reply_markup"].inline_keyboard for b in row)


async def test_renewal_preserves_target_and_resumes(store, methods):
    from vpn_bot.bot.handlers.customer import customer_navigation
    from vpn_bot.db.models import SubscriptionRecord

    async with store() as session:
        owner = await VpnBotRepository(session).get_customer_by_telegram_user_id(7)
        sub = SubscriptionRecord(
            customer_id=owner.id,
            plan_code="premium_30d_50gb",
            status="active",
            quota_gb=50,
            duration_days=30,
            expires_at=datetime.utcnow() + timedelta(days=1),
        )
        session.add(sub)
        await session.commit()
    for _ in range(2):
        q = event("menu:renew")
        await customer_navigation(q)
        q.answer.assert_awaited_once()
    (order,) = await orders(store)
    assert order.operation == "renew" and order.subscription_id == sub.id
    rows = q.message.answer.await_args.kwargs["reply_markup"].inline_keyboard
    detail = await tap(rows[0][0].callback_data)
    assert "3,000 MMK" in detail.edit_text.await_args.args[0]
    await tap(f"pay:cancel:{order.id}")
    async with store() as session:
        original = await session.get(SubscriptionRecord, sub.id)
        assert original.status == "active" and original.expires_at == sub.expires_at
