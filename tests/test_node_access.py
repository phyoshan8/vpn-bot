from datetime import datetime

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from vpn_bot.db.base import Base
from vpn_bot.domain.models import PLAN_80
from vpn_bot.repositories import VpnBotRepository
from vpn_bot.services.node_access import assign_subscription_nodes
from vpn_bot.services.subscriptions import build_subscription


async def _session_factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path}/node-access-test.db")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False), engine


async def test_assign_subscription_nodes_creates_enabled_node_access_records(tmp_path):
    session_factory, engine = await _session_factory(tmp_path)
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        customer = await repo.get_or_create_customer(telegram_user_id=1001, display_name="Shann")
        subscription = await repo.create_subscription(
            build_subscription(
                customer_id=customer.id,
                plan=PLAN_80,
                now=datetime(2026, 1, 1, 12, 0, 0),
                subscription_link="mock-subscription://customer-1/30d_80gb",
            )
        )

        records = await assign_subscription_nodes(repo, subscription.id, ["sg-1", "jp-1"])
        listed = await repo.list_node_access_for_subscription(subscription.id)

    assert [record.node_code for record in records] == ["sg-1", "jp-1"]
    assert all(record.enabled for record in records)
    assert [record.node_code for record in listed] == ["sg-1", "jp-1"]

    await engine.dispose()
