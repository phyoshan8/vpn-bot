from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from vpn_bot.config import Settings
from vpn_bot.db.base import Base
# Import models so metadata is populated before create_all.
from vpn_bot.db import models as _models  # noqa: F401


def make_engine(settings: Settings):
    return create_async_engine(settings.db_url, future=True)


def make_session_factory(settings: Settings) -> async_sessionmaker[AsyncSession]:
    engine = make_engine(settings)
    return async_sessionmaker(engine, expire_on_commit=False)


async def init_db(settings: Settings) -> None:
    engine = make_engine(settings)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await engine.dispose()
