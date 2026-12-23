from types import SimpleNamespace

import pytest

from vpn_bot.domain.order_lifecycle import OrderLifecycle, order_view, pending_states


def order(**changes):
    values = dict(
        order_status="pending_payment",
        payment_status="pending",
        provisioning_status="not_started",
        delivery_status="pending",
    )
    values.update(changes)
    return SimpleNamespace(**values)


def legacy(order_status, payment_status):
    return {
        "order_status": order_status,
        "payment_status": payment_status,
        "provisioning_status": "not_started",
        "delivery_status": "pending",
    }


@pytest.mark.parametrize(
    "changes, expected, pending",
    [
        ({}, OrderLifecycle.AWAITING_PAYMENT, True),
        ({"order_status": "payment_review", "payment_status": "under_review"}, OrderLifecycle.PAYMENT_REVIEW, True),
        ({"order_status": "rejected", "payment_status": "rejected"}, OrderLifecycle.REJECTED, False),
        ({"order_status": "cancelled"}, OrderLifecycle.CANCELLED, False),
        ({"order_status": "expired"}, OrderLifecycle.EXPIRED, False),
        ({"order_status": "pending_payment", "provisioning_status": "failed"}, OrderLifecycle.FAILED, False),
        (
            {"order_status": "payment_review", "payment_status": "under_review", "provisioning_status": "failed"},
            OrderLifecycle.FAILED,
            False,
        ),
        (
            {"order_status": "provisioning", "payment_status": "approved", "provisioning_status": "retrying"},
            OrderLifecycle.PROVISIONING,
            False,
        ),
        (
            {"order_status": "active", "payment_status": "approved", "provisioning_status": "provisioned"},
            OrderLifecycle.DELIVERY,
            False,
        ),
        (
            {
                "order_status": "active",
                "payment_status": "approved",
                "provisioning_status": "provisioned",
                "delivery_status": "delivered",
            },
            OrderLifecycle.ACTIVE,
            False,
        ),
    ],
)
def test_lifecycle_matrix(changes, expected, pending):
    row = order(**changes)
    assert order_view(row).lifecycle == expected
    assert pending_states(row) is pending
    assert order_view(row).actionable is pending


@pytest.mark.parametrize(
    "order_id, changes, expected, actionable",
    [
        (
            1,
            legacy("approved", "approved"),
            OrderLifecycle.PROVISIONING,
            False,
        ),
        (
            11,
            legacy("cancelled", "pending"),
            OrderLifecycle.CANCELLED,
            False,
        ),
        (
            20,
            legacy("rejected", "pending"),
            OrderLifecycle.REJECTED,
            False,
        ),
        (
            23,
            legacy("cancelled", "rejected"),
            OrderLifecycle.REJECTED,
            False,
        ),
    ],
)
def test_live_legacy_order_combinations(order_id, changes, expected, actionable):
    view = order_view(order(**changes))
    assert view.lifecycle == expected, order_id
    assert view.actionable is actionable


