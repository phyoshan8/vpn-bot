from __future__ import annotations

from datetime import datetime

from aiogram import F, Router
from aiogram.filters import CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from vpn_bot.bot.i18n import MENU_LABELS, tr
from vpn_bot.bot.keyboards import (
    language_keyboard,
    main_menu,
    payment_methods_keyboard,
    plans_keyboard,
    support_keyboard,
)
from vpn_bot.config import load_settings
from vpn_bot.db.models import PaymentMethodRecord, SubscriptionRecord
from vpn_bot.db.session import make_session_factory
from vpn_bot.integrations.factory import build_provisioner
from vpn_bot.repositories import VpnBotRepository
from vpn_bot.services.order_approval import approve_order_and_provision
from vpn_bot.services.orders import create_purchase_order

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


def _format_account_text(subscription: SubscriptionRecord | None, locale: str = "en") -> str:
    if subscription is None:
        return tr(
            locale,
            "လက်ရှိ active subscription မရှိသေးပါ။ Package များမှ စတင်ဝယ်ယူနိုင်ပါတယ်။",
            "No active subscription found. Use View Plans to start a purchase.",
        )
    link = subscription.subscription_link or tr(
        locale, "Link ပြင်ဆင်နေဆဲပါ။ Support ကိုဆက်သွယ်ပါ။", "Not delivered yet. Please contact support."
    )
    return "\n".join(
        [
            tr(locale, "👤 <b>သင့်အကောင့်</b>", "👤 <b>My Account</b>"),
            f"📦 {tr(locale, 'Package', 'Plan')}: <b>{subscription.plan_code}</b>",
            f"📊 {tr(locale, 'အသုံးပြုမှု', 'Usage')}: <b>{subscription.used_gb} / {subscription.quota_gb} GB</b>",
            f"⏳ {tr(locale, 'သက်တမ်းကုန်မည့်နေ့', 'Expires')}: <b>{subscription.expires_at:%Y-%m-%d}</b>",
            f"📌 Status: <b>{getattr(subscription, 'status', 'active')}</b>",
            "",
            f"<code>{link}</code>",
        ]
    )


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


ALL_MENU_TEXT = {labels[lang] for labels in MENU_LABELS.values() for lang in ("my", "en")}


@router.message(F.text.in_(ALL_MENU_TEXT))
async def handle_menu_action(message: Message) -> None:
    settings, session_factory, customer, locale = await _customer_context(message)
    text = message.text or ""
    key = next((name for name, labels in MENU_LABELS.items() if text in labels.values()), "")
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        if key == "plans":
            plans = await repo.list_enabled_plans()
            await message.answer(
                tr(locale, "📦 Package ရွေးပါ။", "📦 Choose a package."), reply_markup=plans_keyboard(plans, locale)
            )
        elif key in {"account", "usage", "resend"}:
            subscription = await repo.get_latest_subscription_for_telegram_user(customer.telegram_user_id)
            await message.answer(_format_account_text(subscription, locale))
        elif key == "renew":
            subscription = await repo.get_latest_subscription_for_telegram_user(customer.telegram_user_id)
            if subscription is None:
                await message.answer(tr(locale, "Renew လုပ်ရန် account မရှိသေးပါ။", "No account is available to renew."))
            else:
                order = await repo.create_order(customer.id, subscription.plan_code, notes="renewal")
                order.operation = "renew"
                order.subscription_id = subscription.id
                await session.commit()
                methods = await repo.list_payment_methods()
                await message.answer(
                    tr(
                        locale,
                        f"🔄 Renewal order <b>#{order.id}</b> အတွက် payment နည်းလမ်းရွေးပါ။",
                        f"🔄 Choose payment for renewal order <b>#{order.id}</b>.",
                    ),
                    reply_markup=payment_methods_keyboard(order.id, methods),
                )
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
        if plan.is_trial and customer.trial_used:
            await query.message.answer(
                tr(locale, "ဒီ account က trial အသုံးပြုပြီးပါပြီ။", "This account has already used the trial.")
            )
            await query.answer()
            return

    order = await create_purchase_order(
        session_factory,
        customer.telegram_user_id,
        customer.display_name,
        code,
        username=customer.username,
        default_locale=locale,
    )
    if plan.is_trial:
        async with session_factory() as session:
            repo = VpnBotRepository(session)
            current = await repo.get_customer_by_telegram_user_id(customer.telegram_user_id)
            if current:
                await repo.mark_trial_used(current)
        approved = await approve_order_and_provision(
            session_factory,
            order.id,
            build_provisioner(settings),
            datetime.utcnow(),
            settings.default_node_codes,
            settings.public_base_url,
        )
        async with session_factory() as session:
            subscription = await session.get(SubscriptionRecord, approved.subscription_id)
        await query.message.answer(_format_account_text(subscription, locale))
    else:
        async with session_factory() as session:
            methods = await VpnBotRepository(session).list_payment_methods()
        await query.message.answer(
            tr(
                locale,
                f"💳 Order <b>#{order.id}</b> အတွက် payment နည်းလမ်းရွေးပါ။",
                f"💳 Choose payment for order <b>#{order.id}</b>.",
            ),
            reply_markup=payment_methods_keyboard(order.id, methods),
        )
    await query.answer()


@router.callback_query(F.data.startswith("payment:"))
async def handle_payment_method(query: CallbackQuery) -> None:
    _, session_factory, _, locale = await _customer_context(query)
    _, raw_order_id, raw_method_id = (query.data or "").split(":", 2)
    async with session_factory() as session:
        method = await session.get(PaymentMethodRecord, int(raw_method_id))
    if method is None or not method.enabled:
        await query.answer("Payment method unavailable", show_alert=True)
        return
    payment_header = (
        f"💳 <b>{method.display_name}</b>\n"
        f"👤 <code>{method.account_name}</code>\n"
        f"📞 <code>{method.account_number}</code>\n\n"
    )
    payment_my = payment_header + f"ငွေပေးပြီး screenshot ကို ဒီ chat ထဲပို့ပါ။\n🧾 Order: <b>#{raw_order_id}</b>"
    payment_en = payment_header + f"Pay and send the screenshot in this chat.\n🧾 Order: <b>#{raw_order_id}</b>"
    await query.message.answer(tr(locale, payment_my, payment_en))
    await query.answer()


@router.message(F.photo)
async def handle_payment_screenshot(message: Message) -> None:
    settings, session_factory, customer, locale = await _customer_context(message)
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        order = await repo.get_latest_order_for_telegram_user(customer.telegram_user_id)
        if order is None or order.payment_status not in {"pending", "under_review"}:
            await message.answer(tr(locale, "Pending order မရှိသေးပါ။", "No pending order was found."))
            return
        await repo.attach_payment_proof(order.id, message.photo[-1].file_id)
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
