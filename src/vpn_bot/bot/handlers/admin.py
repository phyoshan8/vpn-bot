from aiogram import Router
from aiogram.types import Message

from vpn_bot.bot.keyboards import admin_menu

router = Router(name="admin")


@router.message(lambda m: m.text == "/admin")
async def handle_admin(message: Message) -> None:
    await message.answer("Admin menu", reply_markup=admin_menu())


@router.message(lambda m: m.text == "Pending Payments")
async def handle_pending_payments(message: Message) -> None:
    await message.answer("Pending payment review queue is scaffolded.")


@router.message(lambda m: m.text == "Search Customer")
async def handle_search_customer(message: Message) -> None:
    await message.answer("Customer search is scaffolded.")


@router.message(lambda m: m.text == "Retry Provisioning")
async def handle_retry_provisioning(message: Message) -> None:
    await message.answer("Provisioning retry action is scaffolded.")


@router.message(lambda m: m.text == "Resend Access")
async def handle_resend_access(message: Message) -> None:
    await message.answer("Resend access action is scaffolded.")
