from __future__ import annotations

import asyncio
import logging
import re
import unicodedata
from datetime import datetime
from functools import partial
from html import escape

from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import select

from vpn_bot.bot.display import access_link, expired, expiry_text, plan_name, status, trial
from vpn_bot.bot.i18n import MENU_LABELS, tr
from vpn_bot.bot.keyboards import (
    customer_actions,
    language_keyboard,
    main_menu,
    payment_controls,
    payment_methods_keyboard,
    plans_keyboard,
    support_keyboard,
)
from vpn_bot.config import load_settings
from vpn_bot.db.models import OrderRecord, PaymentMethodRecord, SubscriptionRecord
from vpn_bot.db.session import make_session_factory, write
from vpn_bot.domain.order_lifecycle import pending_states
from vpn_bot.integrations.factory import build_provisioner
from vpn_bot.repositories import VpnBotRepository
from vpn_bot.services.fulfillment import deliver, reserve_trial
from vpn_bot.services.order_approval import approve_order_and_provision
from vpn_bot.services.orders import create_purchase_order
from vpn_bot.services.payments import available

router = Router(name="customer")

# Backward-compatible aliases for people who still have the old reply keyboard.
PURCHASE_TEXT_TO_PLAN_CODE = {
    "Buy 80 GB": "30d_80gb",
    "Buy 120 GB": "30d_120gb",
    "💳 Premium ဝယ်ရန်": "30d_50gb",
    "💳 Buy Premium": "30d_50gb",
}


def _plan_code_for_purchase_text(text: str | None) -> str | None:
    return PURCHASE_TEXT_TO_PLAN_CODE.get(text or "")


def _can_renew(subscription):
    return bool(
        subscription
        and subscription.plan_code
        and subscription.plan_code != "custom"
        and not trial(subscription.plan_code)
        and subscription.status not in {"trial", "revoked"}
        and not subscription.key_sync
    )


def _format_account_text(subscription: SubscriptionRecord | None, locale: str = "en") -> str:
    if subscription is None:
        return tr(locale, "အကောင့် မရှိသေးပါ။ ဝယ်ရန်ကို နှိပ်ပါ။", "No subscription yet. Tap Buy to choose a plan.")
    limit = f"{subscription.quota_gb} GB" if subscription.quota_gb else tr(locale, "အကန့်အသတ်မရှိ", "Unlimited")
    lines = [
        tr(locale, "👤 <b>သင့်အကောင့်</b>", "👤 <b>My Account</b>"),
        f"📦 {tr(locale, 'အစီအစဉ်', 'Plan')}: <b>{plan_name(subscription.plan_code, locale, subscription)}</b>",
        f"📊 {tr(locale, 'အသုံးပြုမှု', 'Usage')}: <b>{subscription.used_gb} / {limit}</b>",
        "📌 " + status(subscription, locale),
        expiry_text(subscription, locale),
    ]
    link = access_link(subscription)
    if link:
        lines.append(f"<code>{escape(link)}</code>")
    elif not expired(subscription) and subscription.status in {"active", "trial"}:
        lines.append(tr(locale, "လင့်ခ် မရရှိသေးပါ။ အကူအညီတောင်းပါ။", "Link unavailable. Contact support."))
    return "\n".join(filter(None, lines))


def is_account(text):
    cleaned = re.sub(r"[^a-z\u1000-\u109f]", "", unicodedata.normalize("NFC", text or "").lower())
    return cleaned in {
        "account",
        "myaccount",
        "vpnaccount",
        "myvpnaccount",
        "အကောင့်",
        "အကောင့်",
        "ကျွန်ုပ်၏အကောင့်",
        "ကျွန်ုပ်အကောင့်",
        "မိမိအကောင့်",
        "မိမိ၏အကောင့်",
        "သင့်အကောင့်",
    }


async def show_account(event, message):
    locale = "my"
    # Never publish a key in a group or an inline message shared with other users.
    if not hasattr(message, "answer") or getattr(getattr(message, "chat", None), "type", "private") != "private":
        answer = partial(event.bot.send_message, event.from_user.id)
    else:
        answer = message.answer
    try:
        settings = load_settings()
        locale = settings.default_locale
        factory = make_session_factory(settings)
        pending = None
        async with asyncio.timeout(5), factory() as session:
            repo = VpnBotRepository(session)
            customer = await repo.get_customer_by_telegram_user_id(event.from_user.id)
            if customer:
                locale = customer.locale
            sub = await repo.get_latest_subscription_for_telegram_user(event.from_user.id)
            if sub and access_link(sub):
                pending = await session.scalar(
                    select(OrderRecord.id).where(
                        OrderRecord.subscription_id == sub.id,
                        OrderRecord.customer_id == customer.id,
                        OrderRecord.operation == "trial",
                        OrderRecord.delivery_status != "delivered",
                    )
                )
        if pending:
            if not await deliver(factory, event.bot, pending):
                await answer(tr(locale, "ခဏနေ ပြန်ကြိုးစားပါ။", "Delivery pending. Please retry shortly."))
            return
        markup = customer_actions(locale, link=access_link(sub), renew=_can_renew(sub))
        await asyncio.wait_for(answer(_format_account_text(sub, locale), reply_markup=markup), 10)
    except Exception as exc:
        logging.warning("Account response failed category=%s", type(exc).__name__)
        text = tr(locale, "အကောင့် ကြည့်ရန် ခဏနေ ပြန်ကြိုးစားပါ။", "Could not load your account. Please try again shortly.")
        await answer(text, parse_mode=None)


ACCOUNT_CALLBACKS = {
    "account",
    "my_account",
    "myaccount",
    "menu:account",
    "menu:my_account",
    "menu_account",
    "customer:account",
    "show_account",
    "account_info",
    "nav:my_account",
    "account:view",
    "nav:account",
    "user:account",
    "account:show",
    "account:open",
}


@router.callback_query(F.data.in_(ACCOUNT_CALLBACKS | {"menu:back", "menu:plans", "menu:support", "menu:renew"}))
async def customer_navigation(query: CallbackQuery):
    try:
        await asyncio.wait_for(query.answer(), 2)
    except Exception as exc:
        logging.warning("Navigation acknowledgement failed category=%s", type(exc).__name__)
    if query.data in ACCOUNT_CALLBACKS:
        await show_account(query, query.message)
        return
    if not hasattr(query.message, "answer"):
        await query.bot.send_message(query.from_user.id, "/account — အကောင့် / My Account")
        return
    await menu_action(query, query.message, query.data.split(":")[1])


async def _customer_context(message_or_query: Message | CallbackQuery):
    user = message_or_query.from_user
    settings = load_settings()
    session_factory = make_session_factory(settings)
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        customer = await repo.get_or_create_customer(
            telegram_user_id=user.id,
            display_name=user.full_name or str(user.id),
            username=user.username,
            default_locale=settings.default_locale,
        )
        locale = customer.locale or settings.default_locale
    return settings, session_factory, customer, locale


@router.message(CommandStart())
async def handle_start(message: Message) -> None:
    settings, _, _, locale = await _customer_context(message)
    await message.answer(
        tr(
            locale,
            f"🛍️ <b>{settings.brand_name}</b> မှကြိုဆိုပါတယ်။\n\nအောက်ကခလုတ်တွေကိုသုံးပြီး စတင်နိုင်ပါတယ်။",
            f"🛍️ <b>Welcome to {settings.brand_name}</b>\n\nUse the buttons below to get started.",
        ),
        reply_markup=main_menu(locale, message.from_user.id in settings.admin_ids),
    )


ALL_MENU_TEXT = {labels[lang] for name, labels in MENU_LABELS.items() if name != "orders" for lang in ("my", "en")}


@router.message(lambda m: m.text in ALL_MENU_TEXT or is_account(m.text))
async def handle_menu_action(message: Message) -> None:
    key = next((name for name, labels in MENU_LABELS.items() if message.text in labels.values()), "")
    if is_account(message.text) or key in {"account", "usage", "resend"}:
        await show_account(message, message)
        return
    await menu_action(message, message, key)


async def menu_action(event, message, key):
    settings, session_factory, customer, locale = await _customer_context(event)
    if key == "back":
        await message.answer(
            tr(locale, "ပင်မမီနူး", "Main menu"), reply_markup=main_menu(locale, event.from_user.id in settings.admin_ids)
        )
        return
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        if key == "plans":
            plans = await repo.list_enabled_plans()
            await message.answer(
                tr(locale, "📦 Package ရွေးပါ။", "📦 Choose a package."), reply_markup=plans_keyboard(plans, locale)
            )
        elif key == "renew":
            subscription = await repo.get_latest_subscription_for_telegram_user(customer.telegram_user_id)
            if subscription is None or not _can_renew(subscription):
                await message.answer(tr(locale, "Renew လုပ်ရန် account မရှိသေးပါ။", "No account is available to renew."))
            else:
                order = await repo.create_order(customer.id, subscription.plan_code, notes="renewal")
                order.operation = "renew"
                order.subscription_id = subscription.id
                await session.commit()
                methods = await repo.list_payment_methods()
                await show_methods(message, order.id, methods, locale)
        elif key == "setup":
            guide_my = (
                "📱 <b>အသုံးပြုနည်း</b>\n\n"
                "1. Client app ကို install လုပ်ပါ။\n"
                "2. Bot ပို့ထားသော link ကို copy/import လုပ်ပါ။\n"
                "3. Profile ကိုရွေးပြီး Connect နှိပ်ပါ။"
            )
            guide_en = (
                "📱 <b>Setup guide</b>\n\n"
                "1. Install a client app.\n"
                "2. Copy/import the link from this bot.\n"
                "3. Select the profile and tap Connect."
            )
            await message.answer(tr(locale, guide_my, guide_en))
        elif key == "support":
            await message.answer(
                tr(locale, "🆘 ပြဿနာအမျိုးအစားရွေးပါ။", "🆘 Choose the issue type."),
                reply_markup=support_keyboard(locale, settings.support_url),
            )
        elif key == "language":
            await message.answer("🌐 ဘာသာစကားရွေးပါ / Choose language", reply_markup=language_keyboard())


@router.callback_query(F.data.startswith("language:"))
async def handle_language(query: CallbackQuery) -> None:
    settings, session_factory, _, _ = await _customer_context(query)
    locale = (query.data or "").split(":", 1)[1]
    if locale not in {"my", "en"}:
        await query.answer("Invalid language", show_alert=True)
        return
    async with session_factory() as session:
        await VpnBotRepository(session).set_customer_locale(query.from_user.id, locale)
    await query.message.answer(
        "✅ ဘာသာစကားကို မြန်မာလို သတ်မှတ်ပြီးပါပြီ။" if locale == "my" else "✅ Language set to English.",
        reply_markup=main_menu(locale, query.from_user.id in settings.admin_ids),
    )
    await query.answer()


@router.callback_query(F.data.startswith("plan:"))
async def handle_plan_choice(query: CallbackQuery) -> None:
    settings, session_factory, customer, locale = await _customer_context(query)
    code = (query.data or "").split(":", 1)[1]
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        plan = await repo.get_plan(code)
        if plan is None or not plan.enabled:
            await query.answer("Package not found", show_alert=True)
            return
    await query.answer()
    if plan.is_trial:
        try:
            order_id = await reserve_trial(session_factory, query.from_user.id, code, settings.admin_ids, query.id)
            if order_id is None:
                await query.message.answer(
                    tr(locale, "ဒီ account က trial အသုံးပြုပြီးပါပြီ။", "This account has already used the trial.")
                )
                return
            approved = await approve_order_and_provision(
                session_factory,
                order_id,
                build_provisioner(settings),
                datetime.utcnow(),
                settings.default_node_codes,
                settings.public_base_url,
            )
            if approved.provisioning_status == "provisioned" and await deliver(session_factory, query.bot, order_id):
                return
        except Exception as exc:
            logging.warning("Trial interrupted category=%s", type(exc).__name__)
        await query.message.answer(
            tr(locale, "Trial မပြီးသေးပါ။ ခဏနေ ပြန်ကြိုးစားပါ။", "Trial delivery pending. Please retry shortly.")
        )
        return

    order = await create_purchase_order(
        session_factory,
        customer.telegram_user_id,
        customer.display_name,
        code,
        username=customer.username,
        default_locale=locale,
    )
    async with session_factory() as session:
        methods = await VpnBotRepository(session).list_payment_methods()
    await show_methods(query.message, order.id, methods, locale)


async def show_methods(message, order_id, methods, locale, *, edit=False):
    rows = payment_methods_keyboard(order_id, methods).inline_keyboard
    text = tr(locale, f"#{order_id} အတွက် ငွေပေးချေနည်းရွေးပါ။", f"Choose payment for order #{order_id}.")
    if not methods:
        text = tr(locale, "ငွေပေးချေနည်း မရှိသေးပါ။ Support ကို ဆက်သွယ်ပါ။", "Payment is unavailable. Please contact support.")
    rows.extend(payment_controls(order_id, locale))
    send = message.edit_text if edit else message.answer
    await send(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.regexp(r"^(payment:[0-9]+:[0-9]+|pay:(change|back|cancel):[0-9]+)$"))
async def handle_payment_method(query: CallbackQuery) -> None:
    await query.answer()
    _, factory, customer, locale = await _customer_context(query)
    prefix, action, last = query.data.split(":")
    selecting = prefix == "payment"
    order_id = int(action if selecting else last)

    async def navigate(session):
        repo = VpnBotRepository(session)
        order = await session.get(OrderRecord, order_id, with_for_update=True)
        if not order or order.customer_id != customer.id or not pending_states(order):
            return None
        if action == "cancel":
            order.order_status = "cancelled"
            return "cancel"
        if action == "back" and not order.payment_method_id:
            return "plans"
        if selecting:
            method = await session.get(PaymentMethodRecord, int(last))
            latest = await repo.get_latest_order_for_telegram_user(customer.telegram_user_id)
            if latest.id != order_id or not available(method):
                return None
            order.payment_method_id = method.id
            return method
        order.payment_method_id = None
        return await repo.list_payment_methods()

    result = await write(factory, navigate)
    if result is None:
        await query.message.answer(
            tr(locale, "အော်ဒါ သို့မဟုတ် ငွေပေးချေနည်း မရနိုင်ပါ။", "Order or method unavailable. Use your latest order.")
        )
    elif result == "cancel":
        await query.message.edit_text(tr(locale, "အော်ဒါ ပယ်ဖျက်ပြီးပါပြီ။", f"Order #{order_id} cancelled."))
    elif result == "plans":
        async with factory() as session:
            plans = await VpnBotRepository(session).list_enabled_plans()
        await query.message.edit_text(
            tr(locale, "Package ရွေးပါ။", "Choose a package."), reply_markup=plans_keyboard(plans, locale)
        )
    elif isinstance(result, list):
        await show_methods(query.message, order_id, result, locale, edit=True)
    else:
        method = result
        header = (
            f"💳 <b>{escape(method.display_name)}</b>\n👤 <code>{escape(method.account_name)}</code>\n"
            f"📞 <code>{escape(method.account_number)}</code>\n🧾 #{order_id}\n"
        )
        rows = payment_controls(order_id, locale, method.account_number)
        await query.message.edit_text(
            header + tr(locale, "ငွေပေးပြီး screenshot ကို ဒီ chat ထဲပို့ပါ။", "Pay and send the screenshot in this chat."),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )


@router.message(F.photo)
async def handle_payment_screenshot(message: Message) -> None:
    settings, session_factory, customer, locale = await _customer_context(message)
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        order = await repo.get_latest_order_for_telegram_user(customer.telegram_user_id)
        if (
            order is None
            or not pending_states(order)
            or not order.payment_method_id
            or not available(await session.get(PaymentMethodRecord, order.payment_method_id))
        ):
            await message.answer(tr(locale, "Pending order မရှိသေးပါ။", "No pending order was found."))
            return
        try:
            await repo.attach_payment_proof(order.id, message.photo[-1].file_id, order.payment_method_id)
        except KeyError:
            await message.answer(tr(locale, "အော်ဒါ ပြောင်းသွားပါပြီ။", "Order changed. Please check My Orders."))
            return
    await message.answer(
        tr(
            locale,
            f"✅ Order <b>#{order.id}</b> ကို admin စစ်ဆေးနေပါပြီ။",
            f"✅ Order <b>#{order.id}</b> is awaiting admin review.",
        )
    )
    for admin_id in settings.admin_ids:
        await message.bot.send_message(
            admin_id,
            f"🔔 Payment pending\nUser: <code>{customer.telegram_user_id}</code>\nOrder: <b>#{order.id}</b>",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [
                        InlineKeyboardButton(text="✅ Approve", callback_data=f"admin:approve:{order.id}"),
                        InlineKeyboardButton(text="❌ Reject", callback_data=f"admin:reject:{order.id}"),
                    ]
                ]
            ),
        )


@router.callback_query(F.data.startswith("support:"))
async def handle_support_issue(query: CallbackQuery) -> None:
    settings, _, _, locale = await _customer_context(query)
    issue = (query.data or "").split(":", 1)[1]
    for admin_id in settings.admin_ids:
        await query.bot.send_message(
            admin_id, f"🆘 Support request\nUser: <code>{query.from_user.id}</code>\nIssue: <b>{issue}</b>"
        )
    await query.message.answer(
        tr(
            locale,
            "✅ Admin ဆီပို့ပြီးပါပြီ။ Direct support ကိုလည်း ဆက်သွယ်နိုင်ပါတယ်။",
            "✅ Sent to the admin. You can also contact support directly.",
        ),
        reply_markup=support_keyboard(locale, settings.support_url),
    )
    await query.answer()
