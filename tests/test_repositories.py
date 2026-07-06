from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from vpn_bot.db.base import Base
from vpn_bot.domain.enums import OrderStatus, PaymentStatus
from vpn_bot.repositories import VpnBotRepository


async def _session_factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/repo-test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False), engine


async def test_get_or_create_customer_reuses_existing_telegram_user(tmp_path):
    session_factory, engine = await _session_factory(tmp_path)
    async with session_factory() as session:
        repo = VpnBotRepository(session)

        first = await repo.get_or_create_customer(telegram_user_id=1001, display_name="Shann")
        second = await repo.get_or_create_customer(telegram_user_id=1001, display_name="Updated")

        assert first.id == second.id
        assert second.display_name == "Updated"

    await engine.dispose()


async def test_create_order_and_list_pending_payment_orders(tmp_path):
    session_factory, engine = await _session_factory(tmp_path)
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        customer = await repo.get_or_create_customer(telegram_user_id=1001, display_name="Shann")

        order = await repo.create_order(customer_id=customer.id, plan_code="30d_80gb")
        pending_orders = await repo.list_pending_payment_orders()

        assert order.customer_id == customer.id
        assert order.plan_code == "30d_80gb"
        assert order.order_status == OrderStatus.PENDING_PAYMENT.value
        assert order.payment_status == PaymentStatus.PENDING.value
        assert [pending.id for pending in pending_orders] == [order.id]

    await engine.dispose()
