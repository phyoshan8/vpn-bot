from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from vpn_bot.db.base import Base
from vpn_bot.db.models import AdminActionRecord
from vpn_bot.repositories import VpnBotRepository


async def _session_factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/admin-actions-test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False), engine


async def test_log_admin_action_persists_audit_record(tmp_path):
    session_factory, engine = await _session_factory(tmp_path)
    async with session_factory() as session:
        repo = VpnBotRepository(session)

        action = await repo.log_admin_action(
            admin_telegram_user_id=777,
            action_type="approve_order",
            target_ref="order:12",
            notes="approved from Telegram",
        )
        records = (await session.execute(select(AdminActionRecord))).scalars().all()

    assert action.id is not None
    assert len(records) == 1
    assert records[0].admin_telegram_user_id == 777
    assert records[0].action_type == "approve_order"
    assert records[0].target_ref == "order:12"
    assert records[0].notes == "approved from Telegram"

    await engine.dispose()
