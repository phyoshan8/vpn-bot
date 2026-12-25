import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError

from vpn_bot.config import Settings
from vpn_bot.db.models import NodeAccessRecord, OrderRecord, OrderWork, SubscriptionRecord
from vpn_bot.domain.models import TRIAL_PLAN
from vpn_bot.integrations.three_x_ui.client import ThreeXUIClient
from vpn_bot.repositories import VpnBotRepository
from vpn_bot.services.fulfillment import deliver, reserve_trial
from vpn_bot.services.order_approval import approve_order_and_provision
from vpn_bot.services.provisioning import MockProvisioner


async def purchase(store):
    async with store() as session:
        repo = VpnBotRepository(session)
        customer = await repo.get_customer_by_telegram_user_id(7)
        return (await repo.create_order(customer.id, "30d_50gb")).id


async def approve(store, oid, provider=None, nodes=None):
    return await approve_order_and_provision(
        store, oid, provider or MockProvisioner(["test"]), datetime.utcnow(), nodes or ["test"], "https://test.invalid"
    )


async def test_concurrent_approval_delivery_and_renewal(store):
    oid = await purchase(store)
    provider = SimpleNamespace(provision_subscription=AsyncMock(return_value="mock://key"))
    await asyncio.gather(approve(store, oid, provider), approve(store, oid, provider))
    provider.provision_subscription.assert_awaited_once()
    bot = SimpleNamespace(send_message=AsyncMock(return_value=SimpleNamespace(message_id=22)))
    await asyncio.gather(deliver(store, bot, oid), deliver(store, bot, oid))
    assert await deliver(store, bot, oid)
    bot.send_message.assert_awaited_once()
    rid = await purchase(store)
    async with store() as s:
        sub = (await s.scalars(select(SubscriptionRecord))).one()
        order = await s.get(OrderRecord, rid)
        order.operation = "renew"
        order.subscription_id = sub.id
        await s.commit()
    provider.renew_subscription = AsyncMock()
    await asyncio.gather(approve(store, rid, provider), approve(store, rid, provider))
    provider.renew_subscription.assert_awaited_once()
    async with store() as s:
        assert (await s.get(SubscriptionRecord, sub.id)).cycle == 2


async def test_delivery_rehosts_stored_link_and_resend_is_idempotent(store, monkeypatch):
    monkeypatch.setenv("VPN_BOT_SUBSCRIPTION_BASE_URL", "https://vpn.test")
    oid = await purchase(store)
    await approve(store, oid)
    async with store() as s:
        order = await s.get(OrderRecord, oid)
        sub = await s.get(SubscriptionRecord, order.subscription_id)
        token = sub.access_token
        sub.subscription_link = f"https://admin.test/sub/{token}"
        await s.commit()
    bot = SimpleNamespace(send_message=AsyncMock(return_value=SimpleNamespace(message_id=1)))
    assert await deliver(store, bot, oid)
    assert await deliver(store, bot, oid, resend=True)
    assert bot.send_message.await_args_list[0].args[1].endswith(f"/sub/{token}</code>")
    assert bot.send_message.await_args_list[1].args[1].endswith(f"/sub/{token}</code>")
    assert all("https://vpn.test/sub/" in call.args[1] for call in bot.send_message.await_args_list)


async def test_trial_delivery_uses_configured_vpn_host(store, monkeypatch):
    monkeypatch.setenv("VPN_BOT_SUBSCRIPTION_BASE_URL", "https://vpn.test")
    oid = await reserve(store)
    await approve(store, oid)
    async with store() as s:
        order = await s.get(OrderRecord, oid)
        sub = await s.get(SubscriptionRecord, order.subscription_id)
        sub.subscription_link = f"https://admin.test/sub/{sub.access_token}"
        await s.commit()
    bot = SimpleNamespace(send_message=AsyncMock(return_value=SimpleNamespace(message_id=2)))
    assert await deliver(store, bot, oid)
    assert "https://vpn.test/sub/" in bot.send_message.await_args.args[1]


@pytest.mark.parametrize("release", [True, False])
async def test_real_sqlite_lock(store, release):
    oid = await purchase(store)
    async with store() as blocker:
        await blocker.execute(text("BEGIN IMMEDIATE"))
        task = asyncio.create_task(approve(store, oid))
        if release:
            await asyncio.sleep(0.46)
            await blocker.rollback()
            assert (await task).provisioning_status == "provisioned"
        else:
            with pytest.raises(OperationalError):
                await asyncio.wait_for(task, 5)
            await blocker.rollback()
    async with store() as s:
        assert (await s.get(OrderRecord, oid)).provisioning_status == ("provisioned" if release else "not_started")
    assert (await approve(store, oid)).subscription_id


class Panel(ThreeXUIClient):
    def __init__(self):
        super().__init__(
            Settings(
                three_x_ui_base_url="https://panel.invalid",
                three_x_ui_username="fixture",
                three_x_ui_password="fixture",
                default_node_codes=["a", "b"],
            )
        )
        self.clients = {1: [], 2: []}
        self.calls = []
        self.fail = True

    async def _get_inbound_id_by_tag(self, tag):
        return {"a": 1, "b": 2}[tag]

    async def _get_inbound_config(self, inbound_id):
        return {"settings": {"clients": self.clients[inbound_id]}}

    async def _add_client(self, inbound_id, email, total_gb, expiry_days, client_uuid):
        self.calls.append(inbound_id)
        if self.fail and inbound_id == 2:
            raise httpx.ReadTimeout("test")
        self.clients[inbound_id].append(dict(email=email, id=client_uuid))
        raise ValueError("UNIQUE constraint failed")


async def test_duplicate_reconciliation_partial_retry_and_repeat_purchase(store):
    panel = Panel()
    oid = await purchase(store)
    assert not (await approve(store, oid, panel, ["a", "b"])).subscription_id
    panel.fail = False
    assert (await approve(store, oid, panel, ["a", "b"])).subscription_id
    assert panel.calls == [1, 2, 2]
    assert (await approve(store, await purchase(store), panel, ["a", "b"])).subscription_id
    assert len({c["email"] for rows in panel.clients.values() for c in rows}) == 4
    async with store() as s:
        rows = list(await s.scalars(select(NodeAccessRecord)))
        assert len({r.remote_client_id for r in rows}) == 4
    with pytest.raises(ValueError):
        panel._matches(await panel._get_inbound_config(1), panel.clients[1][0]["email"], "unrelated")


async def used(store, user=7):
    async with store() as session:
        return (await VpnBotRepository(session).get_customer_by_telegram_user_id(user)).trial_used


async def reserve(store, user=7, callback="a"):
    return await reserve_trial(store, user, TRIAL_PLAN.code, [42], callback)


@pytest.mark.parametrize("failure", [TimeoutError(), "", "missing key"])
async def test_trial_failure_retry_and_once_per_account(store, failure):
    oid, other = await asyncio.gather(reserve(store), reserve(store, callback="b"))
    assert oid == other
    fake = SimpleNamespace(provision_subscription=AsyncMock(side_effect=[failure, "mock://test"]))
    assert not (await approve(store, oid, fake)).subscription_id
    assert not await used(store)
    assert await reserve(store) == oid
    sub = (await approve(store, oid, fake)).subscription_id
    assert sub and not await used(store)
    bot = SimpleNamespace(send_message=AsyncMock(side_effect=[TimeoutError(), SimpleNamespace(message_id=56)]))
    assert not await deliver(store, bot, oid)
    assert not await used(store)
    assert (await approve(store, await reserve(store), fake)).subscription_id == sub
    assert await deliver(store, bot, oid)
    assert bot.send_message.await_args_list[0] == bot.send_message.await_args_list[1]
    assert await used(store)
    assert await reserve(store) is None
    assert fake.provision_subscription.await_count == 2


async def test_admin_exemption_and_duplicate_update(store):
    bot = SimpleNamespace(send_message=AsyncMock(return_value=SimpleNamespace(message_id=88)))
    first = await reserve(store, 42)
    await approve(store, first)
    assert await deliver(store, bot, first)
    assert await reserve(store, 42) == first
    second = await reserve(store, 42, "b")
    assert first != second
    await approve(store, second)
    assert await deliver(store, bot, second)
    assert not await used(store, 42)


async def test_recover_expired_claim_and_cancelled_order(store):
    oid = await purchase(store)
    async with store() as s:
        s.add(
            OrderWork(order_id=oid, seed="persisted", lease="crashed", until=datetime.utcnow() - timedelta(seconds=5))
        )
        await s.commit()
    assert (await approve(store, oid)).subscription_id
    cancelled = await purchase(store)
    async with store() as s:
        (await s.get(OrderRecord, cancelled)).order_status = "cancelled"
        await s.commit()
    assert not (await approve(store, cancelled)).subscription_id


async def test_expired_undelivered_trial_does_not_strand_user(store):
    oid = await reserve(store)
    first = await approve(store, oid)
    assert not await deliver(store, SimpleNamespace(send_message=AsyncMock(return_value=None)), oid)
    async with store() as s:
        sub = await s.get(SubscriptionRecord, first.subscription_id)
        sub.expires_at = datetime.utcnow() - timedelta(days=1)
        await s.commit()
    assert await reserve(store) != oid
    async with store() as s:
        assert await s.get(OrderRecord, oid)
    assert not await used(store)


async def test_legacy_interrupted_approval_requires_reconciliation(store):
    oid = await purchase(store)
    async with store() as s:
        order = await s.get(OrderRecord, oid)
        order.approval_started_at = datetime.utcnow()
        order.provisioning_status = "retrying"
        await s.commit()
    provider = SimpleNamespace(provision_subscription=AsyncMock())
    for _ in range(2):
        assert not (await approve(store, oid, provider)).subscription_id
    provider.provision_subscription.assert_not_awaited()


async def test_retrying_approval_resumes_with_existing_work_identity(store):
    oid = await purchase(store)
    first = SimpleNamespace(provision_subscription=AsyncMock(side_effect=TimeoutError()))
    failed = await approve(store, oid, first)
    assert failed.provisioning_status == "retrying"
    second = SimpleNamespace(provision_subscription=AsyncMock(return_value="mock://resumed"))
    resumed = await approve(store, oid, second)
    assert resumed.provisioning_status == "provisioned"
    assert resumed.subscription_id is not None
    second.provision_subscription.assert_awaited_once()
