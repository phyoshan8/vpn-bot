from datetime import datetime, timedelta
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


def test_delivered_precedes_legacy_provisioning_and_failed():
    row = order(order_status="provisioning", provisioning_status="failed", delivery_status="delivered")
    assert order_view(row).lifecycle is OrderLifecycle.ACTIVE


def test_subscription_expiry_precedes_delivered():
    row = order(order_status="active", provisioning_status="provisioned", delivery_status="delivered")
    subscription = SimpleNamespace(status="active", expires_at=datetime.utcnow() - timedelta(seconds=1))
    assert order_view(row, subscription=subscription).lifecycle is OrderLifecycle.EXPIRED


def test_rejected_precedes_expired_subscription_label():
    row = order(order_status="rejected", payment_status="pending", delivery_status="delivered")
    subscription = SimpleNamespace(status="expired", expires_at=datetime.utcnow() - timedelta(days=1))
    view = order_view(row, subscription=subscription)
    assert view.lifecycle is OrderLifecycle.REJECTED
    assert view.label == "Payment rejected"


def test_unlinked_delivered_trial_expires_from_plan_duration():
    row = order(
        plan_code="trial_5gb_3d",
        order_status="active",
        provisioning_status="provisioned",
        delivery_status="delivered",
        created_at=datetime.utcnow() - timedelta(days=4),
    )
    assert order_view(row).lifecycle is OrderLifecycle.EXPIRED


@pytest.mark.parametrize("order_id", [1, 6, 7])
def test_stale_order_and_expired_delivered_trials_are_not_actionable(order_id):
    now = datetime.utcnow()
    row = order(order_status="active", provisioning_status="provisioned", delivery_status="delivered")
    if order_id == 1:
        row = order(order_status="approved", payment_status="approved", created_at=now - timedelta(days=30))
        expected = OrderLifecycle.FAILED
        sub = None
    else:
        expected = OrderLifecycle.EXPIRED
        sub = SimpleNamespace(status="trial", expires_at=now - timedelta(days=1))
    view = order_view(row, subscription=sub)
    assert view.lifecycle is expected
    assert view.actionable is False


def test_delivered_not_expired_remains_active():
    row = order(order_status="active", provisioning_status="provisioned", delivery_status="delivered")
    sub = SimpleNamespace(status="active", expires_at=datetime.utcnow() + timedelta(days=1))
    assert order_view(row, subscription=sub).lifecycle is OrderLifecycle.ACTIVE
