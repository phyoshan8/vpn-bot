import asyncio
import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from urllib.parse import urlunsplit
from uuid import uuid4

import pytest
from aiohttp.test_utils import TestClient, TestServer
from sqlalchemy import func, select
from test_admin_messages import headers

from vpn_bot.config import load_settings
from vpn_bot.db.models import KeyAudit, MessageExclusion, NodeAccessRecord, OrderRecord
from vpn_bot.db.models import SubscriptionRecord as Sub
from vpn_bot.services.customer_segments import audience
from vpn_bot.services.key_views import GB, mask
from vpn_bot.web.server import create_web_app

BASE = "/admin-api/keys/"
CREATE = dict(action="create", customer_id=1, plan="30d_50gb", days=30, gb=50, note="manual")
DAY = timedelta(days=1)


@pytest.fixture
async def api(store):
    settings = load_settings()
    settings.telegram_token = "fixture"
    bot = SimpleNamespace(send_message=AsyncMock(return_value=SimpleNamespace(message_id=123)))
    async with TestClient(TestServer(create_web_app(settings, bot, None))) as client:

        async def post(path, body, expected=200, user=42):
            r = await client.post(BASE + path, json=body, headers=headers(user))
            assert r.status == expected
            return await r.json()

        post.bot = bot
        post.client = client
        post.settings = settings
        yield post


async def submit(api, body):
    draft = await api("preview", body)
    return await api("confirm", dict(confirmation=draft["confirmation"], confirmed=True))


def cmd(action, key_id, **kw):
    return dict(action=action, id=key_id, customer_id=1, **kw)


async def legacy(store, days=5):
    identity = str(uuid4())
    async with store() as session:
        sub = Sub(
            id=14,
            customer_id=1,
            plan_code="",
            quota_gb=0,
            duration_days=0,
            status="active",
            expires_at=datetime.utcnow() + DAY * days,
            subscription_link=urlunsplit(("vless", identity + "@example.invalid", "", "", "")),
        )
        session.add(sub)
        await session.flush()
        session.add(
            NodeAccessRecord(
                subscription_id=14, node_code="test", remote_client_id=identity, config_uri=sub.subscription_link
            )
        )
        await session.commit()
        return sub, identity


async def segment(store, expected):
    async with store() as session:
        customers, _ = await audience(session, segment=expected)
        assert 1 in [c["id"] for c in customers]


async def test_create_idempotency_and_lifecycle(api, store, monkeypatch):
    monkeypatch.setenv("VPN_BOT_SUBSCRIPTION_BASE_URL", "https://vpn.test")
    api.settings.subscription_base_url = "https://vpn.test"
    draft = await api("preview", CREATE)
    assert draft["changes"]["plan_name"] and draft["customer"]["id"] == 1
    payload = dict(confirmation=draft["confirmation"], confirmed=True)
    first, second = await asyncio.gather(api("confirm", payload), api("confirm", payload))
    assert first["id"] == second["id"] and (await api("confirm", payload))["outcome"] == "complete"
    key_id = first["id"]
    async with store() as session:
        first_link = (await session.get(Sub, key_id)).subscription_link
    assert first_link.startswith("https://vpn.test/sub/")
    async with store() as session:
        sub = (await session.scalars(select(Sub))).one()
        assert sub.source == "manual" and sub.created_by_admin == 42 and sub.status == "active"
        assert (await session.scalar(select(func.count()).select_from(OrderRecord))) == 0
        assert (await session.scalars(select(NodeAccessRecord))).one().enabled
    await segment(store, "paid_active")
    await submit(api, cmd("renew", key_id, days=2, add_gb=3))
    await submit(api, cmd("edit", key_id, note="new", gb=0, plan="custom", custom="Special"))
    await submit(api, cmd("revoke", key_id))
    await segment(store, "paid_expired")
    assert (await api("list", {"status": "revoked"}))["total"] == 1
    async with store() as session:
        changed = await session.get(Sub, key_id)
        assert changed.revoked_by == 42 and changed.revoked_at and changed.expires_at == sub.expires_at + 2 * DAY
        assert not (await session.scalars(select(NodeAccessRecord))).one().enabled
        assert changed.plan_name == "Special" and changed.quota_gb == 0
    await api("preview", cmd("resend", key_id), 400)
    await submit(api, cmd("renew", key_id, days=1))
    await segment(store, "paid_active")
    async with store() as session:
        renewed = await session.get(Sub, key_id)
        assert not renewed.revoked_at and renewed.status == "active"
        assert (await session.scalars(select(NodeAccessRecord))).one().enabled
        audits = list(await session.scalars(select(KeyAudit).order_by(KeyAudit.id)))
        assert [a.action for a in audits] == ["create", "renew", "edit", "revoke", "renew"]
        assert audits[1].after["quota_gb"] == 53 and audits[1].before["quota_gb"] == 50
        assert all(a.outcome == "complete" and a.admin_id == 42 for a in audits)
    await submit(api, cmd("resend", key_id))
    assert api.bot.send_message.await_args.args[1] == first_link


async def test_orphan_adoption_preserves_identity_and_owner(api, store, caplog):
    sub, identity = await legacy(store)
    await segment(store, "paid_active")
    for query in ("test", "7", "#14", mask(identity)):
        page = await api("list", dict(source="orphan", q=query))
        assert page["total"] == 1 and page["keys"][0]["masked"] == [mask(identity)]
        assert identity not in json.dumps(page)
    await api("preview", dict(action="link", id=14, customer_id=2), 409)
    await submit(api, cmd("link", 14, note="Adopted orphan/manual key"))
    await api("preview", cmd("link", 14), 400)
    assert (await api("list", {"source": "orphan"}))["total"] == 0
    assert (await api("list", {"source": "manual", "customer_id": 1}))["total"] == 1
    async with store() as session:
        current = await session.get(Sub, 14)
        assert current.source == "manual" and current.customer_id == 1 and not current.plan_name
        assert current.expires_at == sub.expires_at and current.quota_gb == 0 and current.status == "active"
        assert current.subscription_link == sub.subscription_link
        assert (await session.scalars(select(NodeAccessRecord))).one().remote_client_id == identity
        audit = (await session.scalars(select(KeyAudit))).one()
        assert audit.before["source"] == "orphan" and audit.after["source"] == "manual"
    history = await (await api.client.get(BASE + "audit", headers=headers())).json()
    assert identity not in json.dumps(history) + caplog.text
    await segment(store, "paid_active")


async def test_expired_trial_renew_and_message_preview(api, store):
    await legacy(store, -1)
    await submit(api, cmd("link", 14, plan="trial_5gb_3d"))
    await segment(store, "trial_expired")
    assert (await api("list", {"status": "expired"}))["total"] == 1
    await submit(api, cmd("renew", 14, days=2))
    await segment(store, "trial_active")
    response = await api.client.post(
        "/admin-api/messages/preview", headers=headers(), json={"segment": "trial_active", "body": "Hi"}
    )
    assert (await response.json())["count"] == 1


async def test_resend_exclusions_and_masking(api, store, caplog):
    _, identity = await legacy(store)
    await api("preview", dict(action="resend", id=14, customer_id=2), 409)
    draft = await api("preview", cmd("resend", 14))
    assert identity not in json.dumps(draft)
    data = dict(confirmation=draft["confirmation"], confirmed=True)
    for _ in range(2):
        assert (await api("confirm", data))["outcome"] == "complete"
    send = api.bot.send_message
    assert send.await_count == 1 and send.await_args.args[0] == 7
    async with store() as s:
        assert (await s.get(Sub, 14)).last_resent_at
        assert (await s.scalars(select(KeyAudit))).one().action == "resend"
        s.add(MessageExclusion(customer_id=1, reason="opted_out"))
        await s.commit()
    await api("preview", cmd("resend", 14), 409)
    assert identity not in caplog.text


async def test_validation_auth_and_double_tap(api, store):
    for path in ("list", "discover", "confirm", "preview"):
        await api(path, {}, 401, user=7)
    assert (await api.client.get(BASE + "audit", headers=headers(7))).status == 401
    for extra in (
        dict(days=0),
        dict(days=True),
        dict(gb=-1),
        dict(plan="invalid"),
        dict(note="x" * 501),
        dict(note=str(uuid4())),
        dict(telegram_id=7),
        dict(gb=1.5),
    ):
        await api("preview", {**CREATE, **extra}, 400)
    await api("preview", dict(action="create", customer_id=1, plan="trial_5gb_3d", expiry="2020-01-01", gb=1), 400)
    await api("confirm", {"confirmed": True}, 400)
    draft = await api("preview", CREATE)
    await api("confirm", dict(confirmed=False, confirmation=draft["confirmation"]), 400)
    async with store() as session:
        assert not await session.scalar(select(Sub.id))


async def test_partial_provisioning_failure_and_reconciliation(api, store, monkeypatch, caplog):
    from vpn_bot.services import key_panel
    from vpn_bot.services.provisioning import MockProvisioner

    provider = MockProvisioner(["test"])
    seed = []
    original = MockProvisioner.provision_subscription

    async def flaky(self, request):
        seed.append(request.provisioning_seed)
        if len(seed) == 1:
            raise RuntimeError("private panel failure")
        return await original(self, request)

    monkeypatch.setattr(MockProvisioner, "provision_subscription", flaky)
    monkeypatch.setattr(key_panel, "build_provisioner", lambda _: provider)
    result = await submit(api, CREATE)
    assert result["outcome"] == "failed"
    await segment(store, "never_started")
    page = await api("list", {"status": "failed"})
    assert page["keys"][0]["sync"] == "failed:create"
    assert (await submit(api, cmd("retry", result["id"])))["outcome"] == "complete"
    assert len(seed) == 2 and seed[0] == seed[1]
    assert "private panel failure" not in caplog.text
    await segment(store, "paid_active")


async def test_cached_usage_when_offline(api, store, monkeypatch):
    from vpn_bot.services import key_panel

    await legacy(store)
    provider = SimpleNamespace(
        usage=AsyncMock(
            side_effect=[
                [SimpleNamespace(limit=5 * GB, traffic=dict(up=GB, down=2 * GB, lastOnline=1700000000000))],
                OSError(),
            ]
        )
    )
    monkeypatch.setattr(key_panel, "build_provisioner", lambda _: provider)
    assert (await submit(api, cmd("usage", 14)))["outcome"] == "complete"
    assert (await submit(api, cmd("usage", 14)))["outcome"] == "unavailable"
    row = (await api("list", {}))["keys"][0]
    assert row["last_online"] and row["used"] == 3 * GB and row["remaining"] == 2 * GB
    assert row["upload"] == GB and row["download"] == 2 * GB


@pytest.fixture
def remote_panel(api, monkeypatch):
    """Exercise the real adapter with only its HTTP boundary replaced."""
    from vpn_bot.integrations.three_x_ui.client import ThreeXUIClient
    from vpn_bot.integrations.three_x_ui.keys import millis

    api.settings.provisioner = "3xui"
    state = SimpleNamespace(writes=[], ignore=False, mismatch=False)
    state.client = dict(
        uuid=str(uuid4()),
        inboundIds=[3],
        email="fixture",
        enable=True,
        totalGB=5 * GB,
        tgId=7,
        expiryTime=millis(datetime.utcnow() + DAY),
        traffic=dict(up=1, down=2, lastOnline=0),
    )

    async def request(self, method, path, **kwargs):
        client = state.client
        assert path.startswith("panel/api/clients/")
        if path.endswith("/list"):
            data = [client.copy()]
        elif path.endswith("/get"):
            detail = client.copy()
            if state.mismatch:
                detail["uuid"] = str(uuid4())
            data = dict(client=detail, inboundIds=[3])
        elif path.endswith("/links/fixture"):
            data = [urlunsplit(("vless", client["uuid"] + "@example.invalid", "", "", ""))]
        elif path.endswith("/update") and method == "POST":
            assert kwargs["params"] == {"email": "fixture"}
            state.writes.append(kwargs["json"])
            if not state.ignore:
                client.update(kwargs["json"])
            data = {}
        else:
            raise ValueError("Unexpected panel endpoint")
        return SimpleNamespace(json=lambda: dict(success=True, obj=data))

    monkeypatch.setattr(ThreeXUIClient, "_request", request)
    return state


async def test_verified_remote_import_renew_revoke_usage_and_readback(api, store, remote_panel, caplog):
    state = remote_panel
    assert not (await api("discover", dict(customer_id=2)))["clients"]
    results = await api("discover", dict(customer_id=1))
    (item,) = results["clients"]
    assert item["masked"] == mask(state.client["uuid"])
    assert state.client["uuid"] not in json.dumps(results)
    body = dict(action="import", customer_id=1, ref=item["ref"])
    await api("preview", {**body, "customer_id": 2}, 400)
    imported = await submit(api, body)
    assert imported["outcome"] == "complete"
    key_id = imported["id"]
    assert not (await api("discover", dict(customer_id=1)))["clients"]
    assert not state.writes
    assert (await submit(api, cmd("revoke", key_id)))["outcome"] == "complete"
    assert state.writes == [dict(enable=False)]
    expiry = (datetime.utcnow() + 10 * DAY).replace(microsecond=0)
    result = await submit(api, cmd("renew", key_id, expiry=expiry.isoformat() + "Z", add_gb=3))
    assert result["outcome"] == "complete"
    assert state.writes[-1]["enable"] is True and state.writes[-1]["totalGB"] == 8 * GB
    assert set(state.writes[-1]) == {"enable", "totalGB", "expiryTime"}
    assert (await submit(api, cmd("usage", key_id)))["outcome"] == "complete"
    (row,) = (await api("list", {}))["keys"]
    assert row["used"] == 3 and row["remaining"] == 8 * GB - 3
    state.mismatch = True
    assert (await submit(api, cmd("revoke", key_id)))["outcome"] == "failed"
    assert len(state.writes) == 2
    state.mismatch = False
    state.ignore = True
    assert (await submit(api, cmd("revoke", key_id)))["outcome"] == "failed"
    async with store() as session:
        sub = await session.get(Sub, key_id)
        assert sub.key_sync == "failed:revoke" and sub.status == "active" and sub.expires_at == expiry
    assert state.client["uuid"] not in caplog.text


async def test_rate_limit_and_stale_preview(store, api):
    await legacy(store)
    preview = await api("preview", cmd("revoke", 14))
    await submit(api, cmd("link", 14))
    await api("confirm", dict(confirmed=True, confirmation=preview["confirmation"]), 409)
    for _ in range(5):
        await submit(api, cmd("resend", 14))
    data = await api("preview", cmd("resend", 14))
    await api("confirm", dict(confirmed=True, confirmation=data["confirmation"]), 429)
    assert api.bot.send_message.await_count == 5


async def test_order_and_trial_source_filters_sort_and_pages(store, api):
    async with store() as session:
        for i in range(1, 23):
            sub = Sub(
                id=i,
                customer_id=1,
                plan_code="trial_5gb_3d" if i == 1 else "30d_50gb",
                status="active",
                duration_days=1,
                expires_at=datetime.utcnow() + i * DAY,
                quota_gb=5,
            )
            session.add(sub)
            await session.flush()
            session.add(
                OrderRecord(
                    customer_id=1,
                    plan_code=sub.plan_code,
                    subscription_id=i,
                    order_status="active",
                    payment_status="approved",
                    provisioning_status="provisioned",
                )
            )
        await session.commit()
    assert (await api("list", dict(source="trial")))["total"] == 1
    page = await api("list", dict(source="order", page=2, sort="latest"))
    assert page["total"] == 21 and page["keys"][0]["id"] == 2
    await api("preview", cmd("link", 1), 400)
    await api("preview", cmd("edit", 2, gb=20), 400)


async def test_create_through_panel_adapter_and_fractional_limit(api, store, monkeypatch):
    from vpn_bot.integrations.three_x_ui.client import ThreeXUIClient
    from vpn_bot.integrations.three_x_ui.keys import millis

    api.settings.provisioner = "3xui"
    api.settings.three_x_ui_base_url = "https://panel.invalid"
    api.settings.three_x_ui_username = api.settings.three_x_ui_password = "fixture"
    clients = []

    async def request(self, method, path, **kwargs):
        if path == "panel/api/clients/list":
            data = clients
        elif path == "panel/api/inbounds/list":
            data = [dict(remark="test", id=1)]
        elif path == "panel/api/inbounds/get/1":
            data = dict(id=1, settings={"clients": clients}, port=443)
        elif path == "panel/api/clients/add":
            assert method == "POST"
            clients.append(dict(**kwargs["json"]["client"], inboundIds=[1]))
            data = None
        else:
            raise ValueError("unexpected request")
        return SimpleNamespace(json=lambda: dict(success=True, obj=data), raise_for_status=lambda: None)

    monkeypatch.setattr(ThreeXUIClient, "_request", request)
    result = await submit(api, CREATE)
    assert result["outcome"] == "complete" and len(clients) == 1
    async with store() as session:
        record = await session.get(Sub, result["id"])
        assert clients[0]["expiryTime"] == millis(record.expires_at)
        assert clients[0]["totalGB"] == 50 * GB
    clients[0].update(totalGB=GB // 2, traffic=dict(up=GB // 4, down=GB // 4))
    assert (await submit(api, cmd("usage", result["id"])))["outcome"] == "complete"
    await segment(store, "paid_expired")
    assert (await api("list", {"status": "suspended"}))["total"] == 1
