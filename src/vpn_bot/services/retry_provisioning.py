from __future__ import annotations

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from vpn_bot.db.models import OrderRecord
from vpn_bot.services.order_approval import approve_order_and_provision
from vpn_bot.services.provisioning import Provisioner


async def retry_order_provisioning(
    session_factory: async_sessionmaker[AsyncSession],
    order_id: int,
    provisioner: Provisioner,
    now: datetime,
    node_codes: list[str] | None = None,
    public_base_url: str | None = None,
) -> OrderRecord:
    return await approve_order_and_provision(
        session_factory=session_factory,
        order_id=order_id,
        provisioner=provisioner,
        now=now,
        node_codes=node_codes,
        public_base_url=public_base_url,
    )
