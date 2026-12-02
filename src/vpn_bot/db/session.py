from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from vpn_bot.config import Settings

# Import models so metadata is populated before create_all.
from vpn_bot.db import models as _models  # noqa: F401
from vpn_bot.db.base import Base
from vpn_bot.db.models import PaymentMethodRecord, PlanRecord
from vpn_bot.domain.models import DEFAULT_PLANS


def make_engine(settings: Settings):
    return create_async_engine(settings.db_url, future=True)


def make_session_factory(settings: Settings) -> async_sessionmaker[AsyncSession]:
    engine = make_engine(settings)
    return async_sessionmaker(engine, expire_on_commit=False)


async def init_db(settings: Settings) -> None:
    engine = make_engine(settings)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        for index, plan in enumerate(DEFAULT_PLANS):
            existing = await session.scalar(select(PlanRecord).where(PlanRecord.code == plan.code))
            if existing is None:
                session.add(
                    PlanRecord(
                        code=plan.code,
                        name_my=plan.name_my or plan.name,
                        name_en=plan.name,
                        duration_days=plan.duration_days,
                        quota_gb=plan.quota_gb,
                        price_minor=plan.price_minor,
                        currency=plan.currency,
                        is_trial=plan.is_trial,
                        enabled=True,
                        sort_order=index * 10,
                    )
                )
        if settings.env == "development":
            demo = await session.scalar(select(PaymentMethodRecord).where(PaymentMethodRecord.code == "demo"))
            if demo is None:
                session.add(
                    PaymentMethodRecord(
                        code="demo",
                        display_name="Demo Pay",
                        account_name="Example Account",
                        account_number="00000000000",
                        instructions_my="Development demo only",
                        instructions_en="Development demo only",
                        enabled=True,
                        sort_order=10,
                    )
                )
        await session.commit()
    await engine.dispose()
