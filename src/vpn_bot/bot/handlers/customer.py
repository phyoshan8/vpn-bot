from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from vpn_bot.bot.keyboards import main_menu
from vpn_bot.services.plans import get_all_plans

router = Router(name="customer")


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


@router.message(lambda m: m.text == "My Account")
async def handle_my_account(message: Message) -> None:
    await message.answer(
        "My Account is scaffolded. It will show your plan, expiry, usage, and resend-access actions once the customer data flow is connected."
    )


@router.message(lambda m: m.text == "Help")
async def handle_help(message: Message) -> None:
    await message.answer(
        "Install the recommended app, import your subscription link, tap Connect, and switch server in the app if one location is slow."
    )
