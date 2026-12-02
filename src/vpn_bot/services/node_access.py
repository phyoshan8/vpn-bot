from __future__ import annotations

from vpn_bot.db.models import NodeAccessRecord
from vpn_bot.repositories import VpnBotRepository


async def assign_subscription_nodes(
    repo: VpnBotRepository,
    subscription_id: int,
    node_codes: list[str],
    config_uris: list[str] | None = None,
) -> list[NodeAccessRecord]:
    records: list[NodeAccessRecord] = []
    for index, node_code in enumerate(node_codes):
        record = await repo.create_node_access(subscription_id, node_code)
        if config_uris and index < len(config_uris):
            record.config_uri = config_uris[index]
            await repo.session.commit()
        records.append(record)
    return records
