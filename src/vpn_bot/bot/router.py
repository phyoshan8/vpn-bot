from aiogram import Router

from vpn_bot.bot.handlers.admin import router as admin_router
from vpn_bot.bot.handlers.customer import router as customer_router


def build_router() -> Router:
    root = Router()
    root.include_router(customer_router)
    root.include_router(admin_router)
    return root
