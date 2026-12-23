"""Canonical, read-only interpretation of the legacy order status columns.

The database keeps its four existing status columns for compatibility.  This
module is the single place where those columns are interpreted for UI and
action decisions.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import and_, or_

from vpn_bot.db.models import OrderRecord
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
    if getattr(order, "order_status", "") == "expired" or (
        subscription is not None
        and (
            getattr(subscription, "status", "") == "expired"
            or getattr(subscription, "expires_at", datetime.max) <= datetime.utcnow()
        )
    ):
        return OrderLifecycle.EXPIRED
    if (
        getattr(order, "order_status", "") == "active"
        and getattr(order, "payment_status", "") == "approved"
        and getattr(order, "provisioning_status", "") == "provisioned"
        and getattr(order, "delivery_status", "pending") == "delivered"
    ):
        return OrderLifecycle.ACTIVE
    if getattr(order, "provisioning_status", "") == "failed" or getattr(order, "order_status", "") == "failed":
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
    if state is OrderLifecycle.REJECTED and getattr(order, "payment_status", "") == "rejected":
        label = "ငွေပေးချေမှု ငြင်းပယ်ထားသည်" if locale == "my" else "Payment rejected"
    elif subscription is not None and (
        getattr(subscription, "status", "") == "expired"
        or getattr(subscription, "expires_at", datetime.max) <= datetime.utcnow()
    ):
        label = "သက်တမ်းကုန်ပြီ" if locale == "my" else "Expired"
    elif subscription is not None and getattr(order, "created_at", None) is not None:
        from vpn_bot.bot.display import stale_preparing

        if stale_preparing(order):
            label = "ဖွင့်မရသေးပါ။ အကူအညီတောင်းပါ။" if locale == "my" else "Setup stalled · Contact support"
    return OrderView(
        state,
        label,
        pending_states(order),
        state in {OrderLifecycle.REJECTED, OrderLifecycle.CANCELLED, OrderLifecycle.EXPIRED, OrderLifecycle.ACTIVE},
    )


def pending_states(order: Any) -> bool:
    return lifecycle(order) in {OrderLifecycle.AWAITING_PAYMENT, OrderLifecycle.PAYMENT_REVIEW}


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


def plan_details(code: str) -> tuple[str, int, str]:
    try:
        plan = find_plan(code)
        return plan.name, plan.price_minor, plan.currency
    except KeyError:
        return code, 0, "MMK"
