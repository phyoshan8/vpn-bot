from __future__ import annotations

from dataclasses import dataclass

from vpn_bot.config import Settings
from vpn_bot.domain.models import Subscription


@dataclass(slots=True)
class ThreeXUIClient:
    settings: Settings

    async def provision_subscription(self, subscription: Subscription) -> str:
        if not self.settings.has_three_x_ui_credentials:
            return f"mock-subscription://customer-{subscription.customer_id}/{subscription.plan_code}"
        # Real HTTP integration will be implemented once access is provided.
        return f"pending-real-3xui://customer-{subscription.customer_id}/{subscription.plan_code}"
