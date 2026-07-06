from __future__ import annotations

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from vpn_bot.db.models import OrderRecord
from vpn_bot.services.order_approval import approve_order_and_provision
from vpn_bot.services.provisioning import ThreeXUIProvisioner


async def retry_order_provisioning(
    session_factory: async_sessionmaker[AsyncSession],
    order_id: int,
    provisioner: ThreeXUIProvisioner,
    now: datetime,
) -> OrderRecord:
    return await approve_order_and_provision(
        session_factory=session_factory,
        order_id=order_id,
        provisioner=provisioner,
        now=now,
    )
