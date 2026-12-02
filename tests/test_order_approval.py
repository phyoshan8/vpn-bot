from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from vpn_bot.db.base import Base
from vpn_bot.db.models import NodeAccessRecord, SubscriptionRecord
from vpn_bot.domain.enums import OrderStatus, PaymentStatus, ProvisioningStatus, SubscriptionStatus
from vpn_bot.repositories import VpnBotRepository
from vpn_bot.services.order_approval import approve_order_and_provision


class FakeProvisioner:
    async def provision_subscription(self, subscription):
        return f"mock-subscription://customer-{subscription.customer_id}/{subscription.plan_code}"


async def _session_factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/approval-test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False), engine


async def test_approve_order_creates_subscription_and_marks_order_active(tmp_path):
    session_factory, engine = await _session_factory(tmp_path)
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        customer = await repo.get_or_create_customer(telegram_user_id=1001, display_name="Shann")
        order = await repo.create_order(customer_id=customer.id, plan_code="30d_80gb")

    approved = await approve_order_and_provision(
        session_factory=session_factory,
        order_id=order.id,
        provisioner=FakeProvisioner(),
        now=datetime(2026, 1, 1, 12, 0, 0),
        node_codes=["sg-1", "jp-1"],
    )

    async with session_factory() as session:
        subscription = (
            await session.execute(select(SubscriptionRecord).where(SubscriptionRecord.customer_id == customer.id))
        ).scalar_one()
        node_access = (
            (await session.execute(select(NodeAccessRecord).where(NodeAccessRecord.subscription_id == subscription.id)))
            .scalars()
            .all()
        )

    assert approved.payment_status == PaymentStatus.APPROVED.value
    assert approved.order_status == OrderStatus.ACTIVE.value
    assert approved.provisioning_status == ProvisioningStatus.PROVISIONED.value
    assert subscription.status == SubscriptionStatus.ACTIVE.value
    assert subscription.plan_code == "30d_80gb"
    assert subscription.subscription_link.startswith("mock-subscription://")
    assert [record.node_code for record in node_access] == ["sg-1", "jp-1"]

    await engine.dispose()


async def test_approving_the_same_order_twice_is_idempotent(tmp_path):
    session_factory, engine = await _session_factory(tmp_path)
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        customer = await repo.get_or_create_customer(telegram_user_id=2002, display_name="Repeat")
        order = await repo.create_order(customer_id=customer.id, plan_code="30d_50gb")

    first = await approve_order_and_provision(
        session_factory,
        order.id,
        FakeProvisioner(),
        datetime(2026, 1, 1),
        ["sg-1"],
    )
    second = await approve_order_and_provision(
        session_factory,
        order.id,
        FakeProvisioner(),
        datetime(2026, 1, 1),
        ["sg-1"],
    )

    async with session_factory() as session:
        subscriptions = (await session.execute(select(SubscriptionRecord))).scalars().all()

    assert first.subscription_id == second.subscription_id
    assert len(subscriptions) == 1
    await engine.dispose()
