from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiohttp.test_utils import TestClient, TestServer

from vpn_bot import main
from vpn_bot.bot.keyboards import admin_dashboard_url, dashboard_keyboard
from vpn_bot.config import Settings, load_settings


@pytest.mark.parametrize(
    "base", ["", "http://127.0.0.1:8787", "https://", "https://test.invalid/admin", "https://user@test.invalid"]
)
def test_production_requires_https_origin(base):
    with pytest.raises(RuntimeError, match="VPN_BOT_PUBLIC_BASE_URL"):
        main._webhook_app(Settings(env="production", public_base_url=base))
    assert dashboard_keyboard(base) is None


async def test_webhook_and_dashboard_same_listener(store, monkeypatch):
    settings = load_settings()
    settings.update_mode = "webhook"
    settings.telegram_token = "123456:test"
    settings.webhook_secret = "test-only"
    settings.public_base_url = "https://test.invalid/"
    bot = SimpleNamespace(
        set_webhook=AsyncMock(), set_chat_menu_button=AsyncMock(), session=SimpleNamespace(close=AsyncMock())
    )
    dispatcher = SimpleNamespace(
        emit_startup=AsyncMock(),
        emit_shutdown=AsyncMock(),
        resolve_used_update_types=lambda: ["message", "callback_query"],
    )
    monkeypatch.setattr(main, "_bot_and_dispatcher", lambda settings: (bot, dispatcher))
    monkeypatch.setattr(main, "lifecycle_worker", AsyncMock())
    async with TestClient(TestServer(main._webhook_app(settings))) as client:
        bot.set_webhook.assert_awaited_once_with(
            "https://test.invalid/telegram/webhook",
            secret_token=settings.webhook_secret,
            allowed_updates=["message", "callback_query"],
        )
        assert bot.set_chat_menu_button.await_count == len(settings.admin_ids) + 1
        assert all(
            call.kwargs["menu_button"].web_app.url == admin_dashboard_url()
            for call in bot.set_chat_menu_button.await_args_list
        )
        assert (
            dashboard_keyboard(settings.public_base_url)
            .inline_keyboard[0][0]
            .web_app.url.startswith("https://test.invalid/admin?v=")
        )
        for path in ("/admin", "/admin/static/app.js", "/admin/static/styles.css"):
            assert (await client.get(path)).status == 200
        index = await (await client.get("/admin")).text()
        assert "/admin/static/app.js?v=" in index
        assert "/admin/static/styles.css?v=" in index
        assert (await (await client.get("/admin-api/health")).json())["mode"] == "webhook"
        assert (await client.get("/admin-api/summary")).status == 401
        assert (await client.post("/telegram/webhook")).status == 403
        assert (await client.get("/admin")).headers["Cache-Control"] == "no-store, no-cache, must-revalidate, max-age=0"
        admin_headers = (await client.get("/admin")).headers
        assert "X-Frame-Options" not in admin_headers
        assert (
            admin_headers["Content-Security-Policy"]
            == "frame-ancestors https://web.telegram.org https://*.telegram.org"
        )
        payment_headers = (await client.get("/payment-miniapp/1")).headers
        assert "X-Frame-Options" not in payment_headers
        assert payment_headers["Content-Security-Policy"] == admin_headers["Content-Security-Policy"]
        webhook_headers = (await client.post("/telegram/webhook")).headers
        assert webhook_headers["X-Frame-Options"] == "DENY"
