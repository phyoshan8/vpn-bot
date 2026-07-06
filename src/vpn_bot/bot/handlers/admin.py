from aiogram import Router
from aiogram.types import Message

from vpn_bot.bot.keyboards import admin_menu
from vpn_bot.config import Settings, load_settings

router = Router(name="admin")


def _is_admin_message(message: Message, settings: Settings) -> bool:
    if message.from_user is None:
        return False
    return message.from_user.id in settings.admin_ids


async def _deny_non_admin(message: Message) -> bool:
    if _is_admin_message(message, load_settings()):
        return False
    await message.answer("Admin access is restricted.")
    return True


@router.message(lambda m: m.text == "/admin")
async def handle_admin(message: Message) -> None:
    if await _deny_non_admin(message):
        return
    await message.answer("Admin menu", reply_markup=admin_menu())


@router.message(lambda m: m.text == "Pending Payments")
async def handle_pending_payments(message: Message) -> None:
    if await _deny_non_admin(message):
        return
    await message.answer("Pending payment review queue is scaffolded.")


@router.message(lambda m: m.text == "Search Customer")
async def handle_search_customer(message: Message) -> None:
    if await _deny_non_admin(message):
        return
    await message.answer("Customer search is scaffolded.")


@router.message(lambda m: m.text == "Retry Provisioning")
async def handle_retry_provisioning(message: Message) -> None:
    if await _deny_non_admin(message):
        return
    await message.answer("Provisioning retry action is scaffolded.")


@router.message(lambda m: m.text == "Resend Access")
async def handle_resend_access(message: Message) -> None:
    if await _deny_non_admin(message):
        return
    await message.answer("Resend access action is scaffolded.")
