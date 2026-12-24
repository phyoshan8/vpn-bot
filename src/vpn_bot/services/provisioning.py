from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from vpn_bot.domain.enums import OrderStatus, ProvisioningStatus
from vpn_bot.domain.models import Order, Subscription


class Provisioner(Protocol):
    async def provision_subscription(self, subscription: Subscription) -> str: ...

    async def set_subscription_enabled(self, remote_client_ids: list[str], enabled: bool) -> None: ...

    async def renew_subscription(self, remote_client_ids: list[str], quota_gb: int, duration_days: int) -> None: ...


@dataclass(slots=True)
class MockProvisioner:
    """Safe deterministic provider for local development and tests."""

    node_codes: list[str]

    async def provision_subscription(self, subscription: Subscription) -> str:
        nodes = self.node_codes or ["demo-1"]
        return "\n".join(
            f"mock-vless://customer-{subscription.customer_id}/{subscription.plan_code}/{node}" for node in nodes
        )

    async def usage(self, remote_client_ids):
        raise NotImplementedError("No panel traffic in mock mode")

    async def key_clients(self):
        return {}

    async def set_subscription_enabled(self, remote_client_ids: list[str], enabled: bool) -> None:
        return None

    async def renew_subscription(self, remote_client_ids: list[str], quota_gb: int, duration_days: int) -> None:
        return None


@dataclass(slots=True)
class ProvisioningResult:
    success: bool
    message: str
    subscription_link: str = ""


async def start_provisioning(order: Order) -> Order:
    order.order_status = OrderStatus.PROVISIONING
    return order


async def execute_provisioning(
    order: Order, subscription: Subscription, provisioner: Provisioner
) -> ProvisioningResult:
    try:
        link = await provisioner.provision_subscription(subscription)
    except Exception as exc:  # pragma: no cover - exact integration errors deferred
        order.provisioning_status = ProvisioningStatus.RETRYING
        return ProvisioningResult(success=False, message=str(exc))

    order.provisioning_status = ProvisioningStatus.PROVISIONED
    order.order_status = OrderStatus.ACTIVE
    subscription.subscription_link = link
    return ProvisioningResult(success=True, message="Provisioned", subscription_link=link)
