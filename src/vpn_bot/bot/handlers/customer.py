from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from vpn_bot.bot.keyboards import main_menu
from vpn_bot.config import load_settings
from vpn_bot.db.models import SubscriptionRecord
from vpn_bot.db.session import make_session_factory
from vpn_bot.repositories import VpnBotRepository
from vpn_bot.services.orders import create_purchase_order
from vpn_bot.services.plans import get_all_plans

router = Router(name="customer")

PURCHASE_TEXT_TO_PLAN_CODE = {
    "Buy 80 GB": "30d_80gb",
    "Buy 120 GB": "30d_120gb",
}


def _plan_code_for_purchase_text(text: str | None) -> str | None:
    if text is None:
        return None
    return PURCHASE_TEXT_TO_PLAN_CODE.get(text)


def _format_account_text(subscription: SubscriptionRecord | None) -> str:
    if subscription is None:
        return "No active subscription found. Use View Plans to start a purchase."

    link = subscription.subscription_link or "Not delivered yet. Please contact support."
    return "\n".join(
        [
            "My Account",
            f"Plan: {subscription.plan_code}",
            f"Usage: {subscription.used_gb} / {subscription.quota_gb} GB",
            f"Expires: {subscription.expires_at:%Y-%m-%d}",
            "Subscription link:",
            link,
        ]
    )


@router.message(CommandStart())
async def handle_start(message: Message) -> None:
    text = (
        "Welcome to vpn-bot.\n\n"
        "Use View Plans to see available options, or My Account if you already have an active subscription."
    )
    await message.answer(text, reply_markup=main_menu())


@router.message(lambda m: m.text == "View Plans")
async def handle_view_plans(message: Message) -> None:
    plans = get_all_plans()
    lines = ["Available plans:"]
    for plan in plans:
        trial = " (trial)" if plan.is_trial else ""
        lines.append(f"- {plan.name}: {plan.quota_gb} GB / {plan.duration_days} days{trial}")
    await message.answer("\n".join(lines))


@router.message(lambda m: _plan_code_for_purchase_text(m.text) is not None)
async def handle_purchase_plan(message: Message) -> None:
    if message.from_user is None:
        await message.answer("I could not identify your Telegram account. Please try /start again.")
        return

    plan_code = _plan_code_for_purchase_text(message.text)
    if plan_code is None:
        return

    settings = load_settings()
    session_factory = make_session_factory(settings)
    display_name = message.from_user.full_name or str(message.from_user.id)
    order = await create_purchase_order(
        session_factory=session_factory,
        telegram_user_id=message.from_user.id,
        display_name=display_name,
        plan_code=plan_code,
    )
    await message.answer(
        "Order created for manual payment review.\n"
        f"Order ID: {order.id}\n"
        "Please send your payment proof to support/admin."
    )


@router.message(lambda m: m.text == "My Account")
async def handle_my_account(message: Message) -> None:
    if message.from_user is None:
        await message.answer("I could not identify your Telegram account. Please try /start again.")
        return

    settings = load_settings()
    session_factory = make_session_factory(settings)
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        subscription = await repo.get_active_subscription_for_telegram_user(message.from_user.id)

    await message.answer(_format_account_text(subscription))


@router.message(lambda m: m.text == "Help")
async def handle_help(message: Message) -> None:
    await message.answer(
        "Install the recommended app, import your subscription link, tap Connect, and switch server in the app if one location is slow."
    )
