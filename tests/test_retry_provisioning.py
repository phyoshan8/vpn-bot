from datetime import datetime

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from vpn_bot.db.base import Base
from vpn_bot.domain.enums import OrderStatus, ProvisioningStatus
from vpn_bot.repositories import VpnBotRepository
from vpn_bot.services.retry_provisioning import retry_order_provisioning


class FakeProvisioner:
    async def provision_subscription(self, subscription):
        return f"mock-subscription://customer-{subscription.customer_id}/{subscription.plan_code}"


async def _session_factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/retry-test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False), engine


async def test_retry_order_provisioning_marks_order_active(tmp_path):
    session_factory, engine = await _session_factory(tmp_path)
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        customer = await repo.get_or_create_customer(telegram_user_id=1001, display_name="Shann")
        order = await repo.create_order(customer_id=customer.id, plan_code="30d_80gb")
        order.provisioning_status = ProvisioningStatus.RETRYING.value
        await session.commit()
        order_id = order.id

    retried = await retry_order_provisioning(
        session_factory=session_factory,
        order_id=order_id,
        provisioner=FakeProvisioner(),
        now=datetime(2026, 1, 1, 12, 0, 0),
    )

    assert retried.order_status == OrderStatus.ACTIVE.value
    assert retried.provisioning_status == ProvisioningStatus.PROVISIONED.value

    await engine.dispose()
