import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

from vpn_bot.config import Settings
from vpn_bot.web.auth import authenticated_admin, validate_telegram_init_data


def _signed_init_data(token: str, user_id: int, auth_date: int) -> str:
    values = {
        "auth_date": str(auth_date),
        "query_id": "test-query",
        "user": json.dumps({"id": user_id}, separators=(",", ":")),
    }
    data_check = "\n".join(f"{key}={values[key]}" for key in sorted(values))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


def test_telegram_init_data_accepts_valid_admin():
    token = "123456:test-token"
    now = int(time.time())
    init_data = _signed_init_data(token, 42, now)
    settings = Settings(telegram_token=token, admin_ids=[42], env="production")

    assert validate_telegram_init_data(init_data, token) == {"id": 42}
    assert authenticated_admin(f"tma {init_data}", settings) == 42


def test_telegram_init_data_rejects_tampering_and_expiry():
    token = "123456:test-token"
    now = int(time.time())
    valid = _signed_init_data(token, 42, now)
    expired = _signed_init_data(token, 42, now - 7200)

    assert validate_telegram_init_data(valid.replace("test-query", "changed"), token) is None
    assert validate_telegram_init_data(expired, token) is None


def test_development_token_is_disabled_in_production():
    development = Settings(admin_ids=[42], env="development", admin_dev_token="local-only")
    production = Settings(admin_ids=[42], env="production", admin_dev_token="local-only")

    assert authenticated_admin("Bearer local-only", development) == 42
    assert authenticated_admin("Bearer local-only", production) is None


async def test_dashboard_routes_and_pending(store):
    from aiohttp.test_utils import TestClient, TestServer

    from vpn_bot.config import load_settings
    from vpn_bot.repositories import VpnBotRepository
    from vpn_bot.web.server import create_web_app

    settings = load_settings()
    settings.telegram_token = "fixture"
    async with store() as s:
        repo = VpnBotRepository(s)
        customer = await repo.get_customer_by_telegram_user_id(7)
        for status in ("awaiting_payment", "under_review", "pending"):
            order = await repo.create_order(customer.id, "30d_50gb")
            order.payment_status = status
            await s.commit()
        assert len(await repo.list_pending_payment_orders()) == 3
    async with TestClient(TestServer(create_web_app(settings, None, None))) as client:
        for path in ("/admin", "/admin/", "/admin/static/app.js", "/admin/static/styles.css", "/admin-api/health"):
            assert (await client.get(path)).status == 200
        endpoint = "/admin-api/summary"
        now = int(time.time())
        for value in (
            "",
            "tma hash=%C3%A9",
            "tma " + _signed_init_data("fixture", 7, now),
            "tma " + _signed_init_data("fixture", 42, now - 7200),
            "tma " + _signed_init_data("fixture", 42, "bad"),
        ):
            assert (await client.get(endpoint, headers={"Authorization": value})).status == 401
        headers = {"Authorization": "tma " + _signed_init_data("fixture", 42, now)}
        assert (await (await client.get(endpoint, headers=headers)).json())["pending_payments"] == 3
        path = "/admin-api/payment-methods"
        data = dict(display_name="fixture", account_name="[admin to set]", account_number="TEST")
        assert (await client.post(path, json=data)).status == 401
        assert (await client.post(path, headers=headers, json=data)).status == 400
        data["account_name"] = "fixture"
        response = await client.post(path, headers=headers, json=data)
        assert response.status == 201
        method_id = (await response.json())["id"]
        response = await client.patch(f"{path}/{method_id}", headers=headers, json={"account_number": "000"})
        assert response.status == 400


async def test_dashboard_orders_exclude_rejected_and_include_amount_fields(store):
    from aiohttp.test_utils import TestClient, TestServer

    from vpn_bot.config import load_settings
    from vpn_bot.repositories import VpnBotRepository
    from vpn_bot.web.server import create_web_app

    settings = load_settings()
    settings.telegram_token = "fixture"
    async with store() as s:
        repo = VpnBotRepository(s)
        customer = await repo.get_customer_by_telegram_user_id(7)
        from vpn_bot.db.models import PaymentMethodRecord

        method = PaymentMethodRecord(
            code="wave", display_name="Wave Money", account_name="private", account_number="synthetic"
        )
        s.add(method)
        plan = await repo.get_plan("30d_50gb")
        plan.price_minor = 4567
        good = await repo.create_order(customer.id, "30d_50gb")
        good.payment_method_id = method.id
        rejected = await repo.create_order(customer.id, "30d_50gb")
        rejected.order_status, rejected.payment_status = "rejected", "pending"
        await s.commit()
        good_id, rejected_id = good.id, rejected.id
    async with TestClient(TestServer(create_web_app(settings, None, None))) as client:
        headers = {"Authorization": "tma " + _signed_init_data("fixture", 42, int(time.time()))}
        response = await client.get("/admin-api/orders", headers=headers)
        assert response.status == 200
        payload = await response.json()
        rows = {row["id"]: row for row in payload["orders"]}
        assert rows[rejected_id]["actionable"] is False
        assert rows[good_id]["amount_display"] == "4,567 MMK"
        assert rows[good_id]["payment_method"] == "Wave Money"
        assert not {"account_name", "account_number"} & rows[good_id].keys()
        assert rows[good_id]["plan_label"]
        assert rows[rejected_id]["status_label"] == "Payment rejected"


async def test_telegram_and_dashboard_approval_share_claim(store):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from aiohttp.test_utils import TestClient, TestServer
    from sqlalchemy import select

    from vpn_bot.bot.handlers.admin import handle_admin_action_callback
    from vpn_bot.config import load_settings
    from vpn_bot.db.models import SubscriptionRecord
    from vpn_bot.repositories import VpnBotRepository
    from vpn_bot.web.server import create_web_app

    settings = load_settings()
    settings.telegram_token = "fixture"
    async with store() as s:
        repo = VpnBotRepository(s)
        customer = await repo.get_customer_by_telegram_user_id(7)
        order = await repo.create_order(customer.id, "30d_50gb")
        order.order_status = "awaiting_payment"
        await s.commit()
        assert [o.id for o in await repo.list_pending_payment_orders()] == [order.id]
    bot = SimpleNamespace(send_message=AsyncMock(return_value=SimpleNamespace(message_id=3)))
    query = SimpleNamespace(
        bot=bot,
        from_user=SimpleNamespace(id=42),
        answer=AsyncMock(),
        message=SimpleNamespace(answer=AsyncMock(), edit_text=AsyncMock()),
        data=f"admin:approve:{order.id}",
    )
    async with TestClient(TestServer(create_web_app(settings, bot, None))) as client:
        headers = {"Authorization": "tma " + _signed_init_data("fixture", 42, int(time.time()))}
        path = f"/admin-api/orders/{order.id}/approve"
        response, _ = await asyncio.gather(client.post(path, headers=headers), handle_admin_action_callback(query))
        assert response.status in (200, 409)
        assert (await client.post(path, headers=headers)).status == 200
        bot.send_message.assert_awaited_once()
        query.answer.assert_awaited_once()
    async with store() as s:
        assert (await s.scalars(select(SubscriptionRecord))).one().customer_id == customer.id
