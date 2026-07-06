from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from vpn_bot.domain.enums import OrderStatus, ProvisioningStatus
from vpn_bot.domain.models import Order, Subscription


class ThreeXUIProvisioner(Protocol):
    async def provision_subscription(self, subscription: Subscription) -> str:
        ...


@dataclass(slots=True)
class ProvisioningResult:
    success: bool
    message: str
    subscription_link: str = ""


async def start_provisioning(order: Order) -> Order:
    order.order_status = OrderStatus.PROVISIONING
    return order


async def execute_provisioning(order: Order, subscription: Subscription, provisioner: ThreeXUIProvisioner) -> ProvisioningResult:
    try:
        link = await provisioner.provision_subscription(subscription)
    except Exception as exc:  # pragma: no cover - exact integration errors deferred
        order.provisioning_status = ProvisioningStatus.RETRYING
        return ProvisioningResult(success=False, message=str(exc))

    order.provisioning_status = ProvisioningStatus.PROVISIONED
    order.order_status = OrderStatus.ACTIVE
    subscription.subscription_link = link
    return ProvisioningResult(success=True, message="Provisioned", subscription_link=link)
