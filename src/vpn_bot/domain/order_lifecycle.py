"""Canonical, read-only interpretation of the legacy order status columns.

The database keeps its four existing status columns for compatibility.  This
module is the single place where those columns are interpreted for UI and
action decisions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy import and_, or_

from vpn_bot.db.models import OrderRecord, PlanRecord
from vpn_bot.services.plans import find_plan


class OrderLifecycle(StrEnum):
    AWAITING_PAYMENT = "awaiting_payment"
    PAYMENT_REVIEW = "payment_review"
    PROVISIONING = "provisioning"
    DELIVERY = "delivery"
    ACTIVE = "active"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    FAILED = "failed"


@dataclass(frozen=True)
class OrderView:
    lifecycle: OrderLifecycle
    label: str
    actionable: bool
    terminal: bool


def lifecycle(order: Any, subscription: Any = None) -> OrderLifecycle:
    # Legacy columns are inconsistent; evaluate them in this fixed precedence.
    if getattr(order, "payment_status", "pending") == "rejected" or getattr(order, "order_status", "") == "rejected":
        return OrderLifecycle.REJECTED
    if getattr(order, "order_status", "") == "cancelled":
        return OrderLifecycle.CANCELLED
    if (
        getattr(order, "order_status", "") == "expired"
        or _trial_expired_without_subscription(order, subscription)
        or (
            subscription is not None
            and (
                getattr(subscription, "status", "") == "expired"
                or getattr(subscription, "expires_at", datetime.max) <= datetime.utcnow()
            )
        )
    ):
        return OrderLifecycle.EXPIRED
    if getattr(order, "delivery_status", "pending") == "delivered":
        return OrderLifecycle.ACTIVE
    if getattr(order, "provisioning_status", "") == "failed" or getattr(order, "order_status", "") == "failed":
        return OrderLifecycle.FAILED
    created_at = getattr(order, "created_at", None)
    if (
        created_at is not None
        and getattr(order, "provisioning_status", "not_started") != "provisioned"
        and getattr(order, "delivery_status", "pending") != "delivered"
        and created_at <= datetime.utcnow() - timedelta(hours=24)
    ):
        return OrderLifecycle.FAILED
    if (
        getattr(order, "provisioning_status", "not_started") == "provisioned"
        and getattr(order, "delivery_status", "pending") != "delivered"
    ):
        return OrderLifecycle.DELIVERY
    if getattr(order, "payment_status", "") == "under_review" or getattr(order, "order_status", "") == "payment_review":
        return OrderLifecycle.PAYMENT_REVIEW
    if getattr(order, "payment_status", "pending") in {"pending", "awaiting_payment"} or getattr(
        order, "order_status", ""
    ) in {"pending_payment", "awaiting_payment"}:
        return OrderLifecycle.AWAITING_PAYMENT
    return OrderLifecycle.PROVISIONING


def _trial_expired_without_subscription(order: Any, subscription: Any = None) -> bool:
    """Infer expiry for delivered trial rows whose legacy FK is missing."""
    if subscription is not None or getattr(order, "delivery_status", "") != "delivered":
        return False
    try:
        plan = find_plan(getattr(order, "plan_code", ""))
    except KeyError:
        return False
    created_at = getattr(order, "created_at", None)
    return bool(plan.is_trial and created_at and created_at + timedelta(days=plan.duration_days) <= datetime.utcnow())


_LABELS = {
    OrderLifecycle.AWAITING_PAYMENT: ("ငွေပေးချေရန် စောင့်နေသည်", "Awaiting payment"),
    OrderLifecycle.PAYMENT_REVIEW: ("ငွေပေးချေမှု စစ်ဆေးနေသည်", "Payment under review"),
    OrderLifecycle.PROVISIONING: ("ချိတ်ဆက်ရန် ပြင်ဆင်နေသည်", "Setting up access"),
    OrderLifecycle.DELIVERY: ("လင့်ခ်ပို့ရန် စောင့်နေသည်", "Waiting for delivery"),
    OrderLifecycle.ACTIVE: ("အသုံးပြုနိုင်သည်", "Active"),
    OrderLifecycle.REJECTED: ("ငွေပေးချေမှု ငြင်းပယ်ထားသည်", "Rejected"),
    OrderLifecycle.CANCELLED: ("ပယ်ဖျက်ပြီး", "Cancelled"),
    OrderLifecycle.EXPIRED: ("သက်တမ်းကုန်ပြီ", "Expired"),
    OrderLifecycle.FAILED: ("ဖွင့်မရသေးပါ။ အကူအညီတောင်းပါ။", "Setup failed"),
}


def order_view(order: Any, locale: str = "en", subscription: Any = None) -> OrderView:
    state = lifecycle(order, subscription)
    label = _LABELS[state][0 if locale == "my" else 1]
    if state is OrderLifecycle.REJECTED:
        label = "ငွေပေးချေမှု ငြင်းပယ်ထားသည်" if locale == "my" else "Payment rejected"
    elif (
        subscription is not None
        and state is not OrderLifecycle.REJECTED
        and (
            getattr(subscription, "status", "") == "expired"
            or getattr(subscription, "expires_at", datetime.max) <= datetime.utcnow()
        )
    ):
        label = "သက်တမ်းကုန်ပြီ" if locale == "my" else "Expired"
    elif state is OrderLifecycle.FAILED and getattr(order, "created_at", None) is not None:
        label = "ဖွင့်မရသေးပါ။ အကူအညီတောင်းပါ။" if locale == "my" else "Setup stalled · Contact support"
    return OrderView(
        state,
        label,
        pending_states(order),
        state in {OrderLifecycle.REJECTED, OrderLifecycle.CANCELLED, OrderLifecycle.EXPIRED, OrderLifecycle.ACTIVE},
    )


def pending_states(order: Any) -> bool:
    return lifecycle(order) in {OrderLifecycle.AWAITING_PAYMENT, OrderLifecycle.PAYMENT_REVIEW}


def customer_pending(order: OrderRecord) -> bool:
    """Only unclaimed manual payments can be cancelled, including pending review."""
    return (
        pending_states(order)
        and order.operation in {"new", "renew"}
        and order.order_status in {"pending_payment", "awaiting_payment", "payment_review"}
        and order.payment_status in {"pending", "awaiting_payment", "under_review"}
        and order.provisioning_status == "not_started"
        and order.delivery_status == "pending"
        and not order.approved_at
        and not order.approval_started_at
    )


def payable(order: OrderRecord) -> bool:
    """A proof freezes the selected method even on inconsistent legacy rows."""
    return (
        customer_pending(order)
        and order.order_status != "payment_review"
        and order.payment_status != "under_review"
        and order.payment_screenshot_file_id is None
    )


def pending_filter():
    # SQL mirror of the only actionable lifecycle states. Terminal/failed rows
    # are excluded explicitly so malformed legacy combinations cannot leak in.
    return and_(
        OrderRecord.order_status.notin_(["cancelled", "rejected", "expired", "failed", "active", "provisioning"]),
        OrderRecord.payment_status != "rejected",
        OrderRecord.provisioning_status != "failed",
        or_(
            OrderRecord.payment_status.in_(["pending", "awaiting_payment", "under_review"]),
            OrderRecord.order_status.in_(["pending_payment", "awaiting_payment", "payment_review"]),
        ),
    )


def plan_details(code: str, plans: dict[str, PlanRecord] | None = None) -> tuple[str, int, str]:
    """Review the current catalog price, falling back for legacy orders."""
    try:
        if plans:
            configured = plans.get(code) or plans.get(find_plan(code).code)
            if configured:
                return configured.name_en, configured.price_minor, configured.currency
        plan = find_plan(code)
        return plan.name, plan.price_minor, plan.currency
    except KeyError:
        return code, 0, "MMK"
