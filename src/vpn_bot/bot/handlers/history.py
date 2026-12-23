import asyncio
import logging
import re
import unicodedata

from aiogram import F, Router
from aiogram.types import InlineKeyboardButton

from vpn_bot.bot.display import order_text
from vpn_bot.bot.i18n import MENU_LABELS, tr
from vpn_bot.bot.keyboards import customer_actions
from vpn_bot.config import load_settings
from vpn_bot.db.session import make_session_factory
from vpn_bot.repositories import VpnBotRepository

router = Router(name="history")


def is_history(text):
    if text in {MENU_LABELS["orders"][locale] for locale in ("my", "en")}:
        return True
    cleaned = re.sub(r"[^a-z\u1000-\u109f]", "", unicodedata.normalize("NFC", text or "").lower())
    return cleaned in {"orders", "myorders", "ကျွန်ုပ်၏အော်ဒါများ", "အော်ဒါများ", "မိမိ၏အော်ဒါများ"} or (
        (text or "").strip().lower() in {"/orders", "/myorders"}
    )


async def history(event, message, offset=0):
    if not hasattr(message, "answer") or getattr(getattr(message, "chat", None), "type", "private") != "private":
        await event.bot.send_message(event.from_user.id, "/orders — အော်ဒါများ / My Orders")
        return
    settings = load_settings()
    locale = settings.default_locale
    try:
        async with asyncio.timeout(4):
            async with make_session_factory(settings)() as session:
                repo = VpnBotRepository(session)
                customer = await repo.get_customer_by_telegram_user_id(event.from_user.id)
                if customer:
                    locale = customer.locale
                orders = await repo.customer_orders(event.from_user.id, offset)
        lines = [tr(locale, "🧾 အော်ဒါများ", "🧾 My Orders")]
        if not orders:
            lines.append(tr(locale, "အော်ဒါမရှိသေးပါ။", "You have no orders yet."))
        for order, sub in orders[:8]:
            lines.append(order_text(order, sub, locale))
        buttons = []
        if offset:
            buttons.append(InlineKeyboardButton(text="←", callback_data=f"orders:{max(0, offset - 8)}"))
        if len(orders) > 8:
            buttons.append(InlineKeyboardButton(text="→", callback_data=f"orders:{offset + 8}"))
        markup = customer_actions(locale, history=True, pagination=buttons)
        await asyncio.wait_for(message.answer("\n\n".join(lines), reply_markup=markup), 8)
    except Exception as exc:
        logging.warning("Order history error category=%s", type(exc).__name__)
        await message.answer(
            tr(locale, "အော်ဒါများ ကြည့်ရန် ခဏနေ ပြန်ကြိုးစားပါ။", "Could not load orders. Please try again shortly."),
            parse_mode=None,
        )


@router.message(lambda m: is_history(m.text))
async def my_orders(message):
    await history(message, message)


@router.callback_query(F.data.regexp(r"^(?:my_orders|orders)(?::[0-9]{1,8})?$"))
async def order_page(query):
    try:
        await asyncio.wait_for(query.answer(), 2)
    except Exception as exc:
        logging.warning("Callback acknowledgment failed category=%s", type(exc).__name__)
    await history(query, query.message, int(query.data.partition(":")[2] or 0))
