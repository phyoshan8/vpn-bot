from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from vpn_bot.db.base import Base
from vpn_bot.domain.enums import OrderStatus, PaymentStatus
from vpn_bot.repositories import VpnBotRepository
from vpn_bot.services.payment_rejection import reject_order_payment


async def _session_factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/reject-test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False), engine


async def test_reject_order_payment_marks_order_rejected_and_cancelled(tmp_path):
    session_factory, engine = await _session_factory(tmp_path)
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        customer = await repo.get_or_create_customer(telegram_user_id=1001, display_name="Shann")
        order = await repo.create_order(customer_id=customer.id, plan_code="30d_80gb")
        order_id = order.id

    rejected = await reject_order_payment(session_factory, order_id, notes="bad receipt")

    assert rejected.payment_status == PaymentStatus.REJECTED.value
    assert rejected.order_status == OrderStatus.CANCELLED.value
    assert rejected.notes == "bad receipt"

    await engine.dispose()
