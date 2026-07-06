from __future__ import annotations

from vpn_bot.db.models import NodeAccessRecord
from vpn_bot.repositories import VpnBotRepository


async def assign_subscription_nodes(
    repo: VpnBotRepository,
    subscription_id: int,
    node_codes: list[str],
) -> list[NodeAccessRecord]:
    records: list[NodeAccessRecord] = []
    for node_code in node_codes:
        records.append(await repo.create_node_access(subscription_id, node_code))
    return records
