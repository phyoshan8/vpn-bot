from aiogram import Router
from aiogram.types import CallbackQuery
from sqlalchemy.exc import OperationalError

from vpn_bot.bot.handlers.admin import router as admin_router
from vpn_bot.bot.handlers.customer import router as customer_router
from vpn_bot.bot.handlers.history import router as history_router


async def database_errors(handler, event, data):
    try:
        return await handler(event, data)
    except OperationalError:
        message = event.message if isinstance(event, CallbackQuery) else event
        await message.answer("ခဏနေ ပြန်ကြိုးစားပါ။ Database busy. Check order status and retry shortly.")


def build_router() -> Router:
    root = Router()
    root.message.outer_middleware(database_errors)
    root.callback_query.outer_middleware(database_errors)
    root.include_router(history_router)
    root.include_router(customer_router)
    root.include_router(admin_router)

    fallback_router = Router(name="fallback")

    @fallback_router.message()
    async def unhandled_message(message):
        await message.answer(
            "မီနူးမှ ရွေးချယ်ပါ။ /orders သို့မဟုတ် My Orders ကို စမ်းကြည့်ပါ။\nPlease choose a menu option or try My Orders."
        )

    # Root handlers run before included routers in aiogram. Keep the catch-all
    # in a child router so registered command/text handlers get first refusal.
    root.include_router(fallback_router)
    return root
