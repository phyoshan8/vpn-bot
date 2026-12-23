from vpn_bot.domain.enums import OrderStatus, PaymentStatus
from vpn_bot.domain.models import Order


def mark_payment_under_review(order: Order) -> Order:
    order.payment_status = PaymentStatus.UNDER_REVIEW
    order.order_status = OrderStatus.PAYMENT_REVIEW
    return order


def approve_payment(order: Order) -> Order:
    order.payment_status = PaymentStatus.APPROVED
    order.order_status = OrderStatus.PAYMENT_APPROVED
    return order


def configured(method):
    if method is None or (method.code or "").strip().casefold() == "demo" or method.deleted_at:
        return False
    fields = (method.display_name, method.account_name, method.account_number)
    for value in fields:
        normalized = "".join(c for c in (value or "").casefold() if c.isalnum())
        if not normalized or normalized in {"none", "null", "tbd", "placeholder", "exampleaccount", "demopay"}:
            return False
        if "administoset" in normalized or "admintoset" in normalized or "developmentdemoonly" in normalized:
            return False
    return any(c.isalnum() and c != "0" for c in method.account_number)


def available(method):
    return configured(method) and method.enabled
