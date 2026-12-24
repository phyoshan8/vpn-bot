import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.methods import SendMessage
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import select
from test_web_auth import _signed_init_data

from vpn_bot.config import load_settings
from vpn_bot.db.models import AdminActionRecord, AdminMessage, CustomerRecord, MessageExclusion, MessageReceipt
from vpn_bot.services.admin_messages import Messenger, interrupt_pending
from vpn_bot.web.server import MESSENGER_KEY, create_web_app

BASE = "/admin-api/messages"
PREVIEW = BASE + "/preview"
SEND = BASE + "/send"
BODY = "<b>literal & text</b>\n<img src=x onerror=alert(1)>"
SEGMENT = {"segment": "never_started", "body": BODY}
METHOD = SendMessage(chat_id=123, text="fixture")


def headers(user=42):
    return {"Authorization": "tma " + _signed_init_data("fixture", user, int(time.time()))}


@pytest.fixture
async def panel(store):
    settings = load_settings()
    settings.telegram_token = "fixture"
    settings.admin_ids = [42, 43]
    bot = SimpleNamespace(send_message=AsyncMock(return_value=SimpleNamespace(message_id=99)))
    app = create_web_app(settings, bot, None)
    async with TestClient(TestServer(app)) as client:
        yield client, app[MESSENGER_KEY]


async def preview(client, target=SEGMENT):
    response = await client.post(PREVIEW, headers=headers(), json=target)
    assert response.status == 200
    return await response.json()


def confirm(data):
    return {"confirmed": True, "idempotency_key": data["idempotency_key"]}


async def test_auth_target_and_text_guards(panel):
    client, worker = panel
    for path in (BASE, BASE + "/1", "/admin-api/customers"):
        assert (await client.get(path, headers=headers(7))).status == 401
    for path in (PREVIEW, SEND):
        assert (await client.post(path, headers=headers(7), json=SEGMENT)).status == 401
    for invalid in (
        {},
        {"body": "test"},
        {"body": "test", "segment": "all"},
        {**SEGMENT, "customer_id": 1},
        {**SEGMENT, "ids": [1]},
        {"customer_id": True, "body": "test"},
        *({**SEGMENT, "body": value} for value in (None, [], "  \n", "x" * 4097, "a\x00b")),
    ):
        assert (await client.post(PREVIEW, headers=headers(), json=invalid)).status == 400
    data = await preview(client, {**SEGMENT, "body": "x" * 4096})
    payload = confirm(data)
    for invalid in (
        SEGMENT,
        {"confirmed": True},
        {"idempotency_key": data["idempotency_key"]},
        {**payload, "confirmed": 1},
        {**payload, "segment": "paid_active"},
        {**payload, "ids": [1]},
    ):
        assert (await client.post(SEND, headers=headers(), json=invalid)).status == 400
    assert (await client.post(SEND, headers=headers(43), json=payload)).status == 409
    worker.bot.send_message.assert_not_called()


async def test_segment_partial_failure_durable_audit_and_concurrent_idempotency(store, panel):
    client, worker = panel
    async with store() as s:
        s.add_all(
            [
                CustomerRecord(id=3, telegram_user_id=300, display_name="Third"),
                CustomerRecord(id=4, telegram_user_id=400, display_name="Opted out"),
            ]
        )
        await s.flush()
        s.add(MessageExclusion(customer_id=4, reason="opted_out"))
        await s.commit()
    data = await preview(client)
    assert data["count"] == 3 and data["excluded"] == 1 and data["body"] == BODY
    assert [c["id"] for c in data["sample"]] == [3, 2, 1]
    worker.bot.send_message.assert_not_called()
    worker.bot.send_message.side_effect = [
        TelegramForbiddenError(method=METHOD, message="blocked"),
        RuntimeError("private text"),
        SimpleNamespace(message_id=123),
    ]
    payload = confirm(data)

    async def submit():
        response = await client.post(SEND, headers=headers(), json=payload)
        assert response.status == 202
        return (await response.json())["id"]

    first, second = await asyncio.gather(submit(), submit())
    assert first == second
    await asyncio.gather(*worker.tasks)
    assert await submit() == first
    assert worker.bot.send_message.await_count == 3
    for call in worker.bot.send_message.await_args_list:
        assert call.args[1] == BODY and call.args[0] != 400
        assert call.kwargs == {"parse_mode": None, "disable_web_page_preview": True}
    for path in (BASE, f"{BASE}/{first}"):
        payload_view = await (await client.get(path, headers=headers())).json()
        (entry,) = payload_view["messages"]
        assert entry["target"] == "never_started" and entry["target_type"] == "segment"
        assert entry["admin_id"] == 42 and entry["body"] == BODY and entry["status"] == "complete"
        assert entry["previewed"] == entry["resolved"] == entry["attempted"] == 3
        assert entry["delivered"] == entry["blocked"] == entry["failed"] == entry["excluded"] == 1
        assert "private text" not in str(entry)
    async with store() as s:
        send = (await s.scalars(select(AdminMessage))).one()
        assert send.idempotency_key == payload["idempotency_key"]
        assert (await s.get(MessageReceipt, (first, 1))).telegram_message_id == 123
        assert (await s.get(MessageReceipt, (first, 2))).error_code == "delivery_uncertain"
        assert (await s.get(MessageReceipt, (first, 3))).status == "blocked"
        assert (await s.get(MessageExclusion, 3)).reason == "unreachable"
        assert (await s.scalars(select(AdminActionRecord))).one().action_type == "message"
    data = await preview(client)
    assert data["count"] == 2 and data["excluded"] == 2
    blocked = await preview(client, {"customer_id": 3, "body": BODY})
    assert blocked["count"] == 0 and blocked["excluded"] == 1
    assert (await client.post(SEND, headers=headers(), json=confirm(blocked))).status == 409
    assert (await Messenger(store, None).submit(42, payload))["id"] == first


async def test_same_size_audience_change_requires_new_preview(store, panel):
    client, worker = panel
    data = await preview(client)
    async with store() as s:
        (await s.get(CustomerRecord, 1)).trial_used = True
        s.add(CustomerRecord(telegram_user_id=123, display_name="new"))
        await s.commit()
    assert (await client.post(SEND, headers=headers(), json=confirm(data))).status == 409
    worker.bot.send_message.assert_not_called()
    async with store() as s:
        assert (await s.scalars(select(AdminMessage))).one().status == "changed"


async def test_individual_flood_control_history_and_rate_limit(panel, store):
    client, worker = panel
    data = await preview(client, {"customer_id": 1, "body": BODY})
    assert data["count"] == 1 and data["sample"][0]["telegram_user_id"] == 7
    worker.bot.send_message.side_effect = [
        TelegramRetryAfter(method=METHOD, message="retry", retry_after=1),
        SimpleNamespace(message_id=66),
    ]
    start = time.monotonic()
    response = await client.post(SEND, headers=headers(), json=confirm(data))
    assert response.status == 202
    await asyncio.gather(*worker.tasks)
    assert time.monotonic() - start >= 1 and worker.bot.send_message.await_count == 2
    async with store() as s:
        send = (await s.scalars(select(AdminMessage))).one()
        assert send.target_type == "customer" and send.target == "1"
        assert (await s.get(MessageReceipt, (send.id, 1))).telegram_message_id == 66
        for i in range(4):
            s.add(
                AdminMessage(
                    idempotency_key=str(i),
                    admin_id=42,
                    target_type="customer",
                    target="1",
                    body="mock",
                    previewed=1,
                    resolved=1,
                    excluded=0,
                    status="sending",
                )
            )
        await s.commit()
    await interrupt_pending(store)
    async with store() as s:
        assert (await s.get(AdminMessage, 2)).status == "interrupted"
    assert (await client.post(SEND, headers=headers(), json=confirm(await preview(client)))).status == 429


async def test_customer_api_filters_and_exclusion_before_dispatch(store, panel):
    client, worker = panel
    response = await client.get("/admin-api/customers?q=7&segment=never_started", headers=headers())
    page = await response.json()
    assert page["total"] == page["counts"]["never_started"] == 1
    assert page["customers"][0]["telegram_user_id"] == 7
    assert (await client.get("/admin-api/customers?segment=unknown", headers=headers())).status == 400
    data = await preview(client)
    async with worker.delivery_lock:
        response = await client.post(SEND, headers=headers(), json=confirm(data))
        assert response.status == 202
        async with store() as session:
            session.add(MessageExclusion(customer_id=1, reason="opted_out"))
            await session.commit()
    await asyncio.gather(*worker.tasks)
    worker.bot.send_message.assert_awaited_once()
    assert worker.bot.send_message.await_args.args[0] == 42
    result = await (await client.get(BASE, headers=headers())).json()
    assert result["messages"][0]["skipped"] == result["messages"][0]["attempted"] == 1
