from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from vpn_bot.db.base import Base
from vpn_bot.domain.enums import PaymentStatus
from vpn_bot.services.orders import create_purchase_order


async def _session_factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/purchase-test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False), engine


async def test_create_purchase_order_creates_customer_and_pending_order(tmp_path):
    session_factory, engine = await _session_factory(tmp_path)

    order = await create_purchase_order(
        session_factory=session_factory,
        telegram_user_id=1001,
        display_name="Shann",
        plan_code="30d_80gb",
    )

    assert order.plan_code == "30d_80gb"
    assert order.payment_status == PaymentStatus.PENDING.value

    await engine.dispose()
