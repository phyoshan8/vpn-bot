from datetime import datetime

import pytest

from vpn_bot.domain.enums import OrderStatus, PaymentStatus
from vpn_bot.domain.models import PLAN_80, Order
from vpn_bot.services.payments import approve_payment
from vpn_bot.services.provisioning import MockProvisioner, execute_provisioning
from vpn_bot.services.subscriptions import build_subscription


@pytest.mark.asyncio
async def test_mock_provisioning_without_credentials():
    client = MockProvisioner(["sg-1"])
    order = Order(customer_id=1, plan_code=PLAN_80.code)
    approve_payment(order)
    subscription = build_subscription(customer_id=1, plan=PLAN_80, now=datetime(2026, 1, 1, 12, 0, 0))
    result = await execute_provisioning(order, subscription, client)
    assert result.success is True
    assert result.subscription_link.startswith("mock-vless://")
    assert order.order_status == OrderStatus.ACTIVE
    assert order.payment_status == PaymentStatus.APPROVED
