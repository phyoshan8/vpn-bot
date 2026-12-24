from __future__ import annotations

import asyncio
import random
from functools import lru_cache

from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from vpn_bot.config import Settings

# Import models so metadata is populated before create_all.
from vpn_bot.db import models as _models  # noqa: F401
from vpn_bot.db.base import Base
from vpn_bot.db.models import PaymentMethodRecord, PlanRecord
from vpn_bot.domain.models import DEFAULT_PLANS


def make_engine(settings: Settings):
    if settings.db_url.startswith("sqlite"):
        options = {} if ":memory:" in settings.db_url else {"poolclass": NullPool}
        return create_async_engine(settings.db_url, hide_parameters=True, connect_args={"timeout": 0.35}, **options)
    return create_async_engine(settings.db_url, hide_parameters=True)


@lru_cache(maxsize=16)
def _factory(url):
    return async_sessionmaker(make_engine(Settings(db_url=url)), expire_on_commit=False)


async def write(factory, operation):
    """Retry only short, local transactions. Never repeat a remote side effect."""
    for attempt in range(4):
        try:
            async with factory() as session, session.begin():
                if session.get_bind().dialect.name == "sqlite":
                    await session.execute(text("BEGIN IMMEDIATE"))
                result = await operation(session)
            return result
        except OperationalError as exc:
            if attempt == 3 or getattr(exc.orig, "sqlite_errorcode", 0) & 255 not in (5, 6):
                raise
            await asyncio.sleep(0.03 * 2**attempt + random.random() * 0.02)


def make_session_factory(settings: Settings) -> async_sessionmaker[AsyncSession]:
    return _factory(settings.db_url)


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
                        enabled=False,
                        sort_order=10,
                    )
                )
        await session.commit()
    await engine.dispose()
