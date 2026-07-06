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
