from __future__ import annotations

import asyncio
import logging
import os
import subprocess

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiohttp import web

from vpn_bot.bot.keyboards import admin_dashboard_url
from vpn_bot.bot.router import build_router
from vpn_bot.config import Settings, load_settings, public_origin
from vpn_bot.db.session import init_db, make_session_factory
from vpn_bot.jobs.runner import lifecycle_worker
from vpn_bot.services.admin_messages import interrupt_pending
from vpn_bot.web.server import create_web_app


def _revision() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], text=True).strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def _bot_and_dispatcher(settings: Settings) -> tuple[Bot, Dispatcher]:
    bot = Bot(settings.telegram_token, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dispatcher = Dispatcher()
    dispatcher.include_router(build_router())
    return bot, dispatcher


async def _poll(settings: Settings) -> None:
    await init_db(settings)
    if not settings.has_telegram_token:
        logging.warning("No Telegram token configured; database initialized and bot startup skipped.")
        return
    bot, dispatcher = _bot_and_dispatcher(settings)
    worker = asyncio.create_task(lifecycle_worker(settings, bot), name="lifecycle-worker")
    try:
        await dispatcher.start_polling(bot)
    finally:
        worker.cancel()


def _webhook_app(settings: Settings) -> web.Application:
    origin = public_origin(settings.public_base_url)
    if settings.env.lower() in {"production", "prod"} and not origin:
        raise RuntimeError("VPN_BOT_PUBLIC_BASE_URL must be a public HTTPS origin in production webhook mode")
    logging.info("Webhook listener %s:%s, dashboard %s/admin", settings.listen_host, settings.listen_port, origin or "")
    if not settings.has_telegram_token:
        raise RuntimeError("VPN_BOT_TELEGRAM_TOKEN is required in webhook mode")
    if not settings.webhook_secret:
        raise RuntimeError("VPN_BOT_WEBHOOK_SECRET is required in webhook mode")
    bot, dispatcher = _bot_and_dispatcher(settings)
    app = create_web_app(settings, bot, dispatcher)

    worker_key = web.AppKey("lifecycle_task", asyncio.Task)

    async def startup(_: web.Application) -> None:
        await init_db(settings)
        await interrupt_pending(make_session_factory(settings))
        await dispatcher.emit_startup(bot=bot)
        from aiogram.types import MenuButtonWebApp, WebAppInfo

        menu = MenuButtonWebApp(text="🔵 Admin Dashboard", web_app=WebAppInfo(url=admin_dashboard_url()))
        for admin_id in settings.admin_ids:
            await bot.set_chat_menu_button(chat_id=admin_id, menu_button=menu)
        await bot.set_chat_menu_button(menu_button=menu)
        app[worker_key] = asyncio.create_task(lifecycle_worker(settings, bot), name="lifecycle-worker")
        if origin:
            await bot.set_webhook(
                f"{origin}/telegram/webhook",
                secret_token=settings.webhook_secret,
                allowed_updates=dispatcher.resolve_used_update_types(),
            )

    async def cleanup(_: web.Application) -> None:
        task = app.get(worker_key)
        if task:
            task.cancel()
        await dispatcher.emit_shutdown(bot=bot)
        await bot.session.close()

    app.on_startup.append(startup)
    app.on_cleanup.append(cleanup)
    return app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = load_settings(load_env_file=True)
    logging.info("VPN bot version commit=%s cwd=%s update_mode=%s", _revision(), os.getcwd(), settings.update_mode)
    if settings.update_mode == "webhook":
        # Subscription feed paths contain bearer credentials.
        web.run_app(_webhook_app(settings), host=settings.listen_host, port=settings.listen_port, access_log=None)
        return
    logging.warning(
        "Polling mode does not serve /admin or /admin-api/. Set VPN_BOT_UPDATE_MODE=webhook "
        "and VPN_BOT_PUBLIC_BASE_URL to a public HTTPS origin for the dashboard."
    )
    asyncio.run(_poll(settings))


if __name__ == "__main__":
    main()
