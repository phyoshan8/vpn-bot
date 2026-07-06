from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from vpn_bot.db.base import Base
from vpn_bot.db.models import SubscriptionRecord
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
    )

    async with session_factory() as session:
        subscription = (
            await session.execute(select(SubscriptionRecord).where(SubscriptionRecord.customer_id == customer.id))
        ).scalar_one()

    assert approved.payment_status == PaymentStatus.APPROVED.value
    assert approved.order_status == OrderStatus.ACTIVE.value
    assert approved.provisioning_status == ProvisioningStatus.PROVISIONED.value
    assert subscription.status == SubscriptionStatus.ACTIVE.value
    assert subscription.plan_code == "30d_80gb"
    assert subscription.subscription_link.startswith("mock-subscription://")

    await engine.dispose()
