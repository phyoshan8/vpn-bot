from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher

from vpn_bot.bot.router import build_router
from vpn_bot.config import load_settings
from vpn_bot.db.session import init_db


async def _run() -> None:
    settings = load_settings()
    await init_db(settings)

    if not settings.has_telegram_token:
        logging.warning("No Telegram token configured yet. Database initialized; bot startup skipped.")
        return

    bot = Bot(settings.telegram_token)
    dispatcher = Dispatcher()
    dispatcher.include_router(build_router())
    await dispatcher.start_polling(bot)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    asyncio.run(_run())


if __name__ == "__main__":
    main()
