from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .enums import OrderStatus, PaymentStatus, ProvisioningStatus, SubscriptionStatus


@dataclass(slots=True)
class Plan:
    code: str
    name: str
    duration_days: int
    quota_gb: int
    price_minor: int = 0
    currency: str = "MMK"
    name_my: str = ""
    is_trial: bool = False


TRIAL_PLAN = Plan(
    code="trial_5gb_3d", name="Free Trial", name_my="အခမဲ့စမ်းသပ်ရန်", duration_days=3, quota_gb=5, is_trial=True
)
PREMIUM_PLAN = Plan(
    code="30d_50gb",
    name="30 Days / 50 GB",
    name_my="၃၀ ရက် / 50 GB",
    duration_days=30,
    quota_gb=50,
    price_minor=3000,
)
# Kept as import-compatible legacy examples. They are not shown in the default catalog.
PLAN_80 = Plan(code="30d_80gb", name="30 Days / 80 GB", duration_days=30, quota_gb=80)
PLAN_120 = Plan(code="30d_120gb", name="30 Days / 120 GB", duration_days=30, quota_gb=120)
DEFAULT_PLANS = [TRIAL_PLAN, PREMIUM_PLAN]
ALL_KNOWN_PLANS = [*DEFAULT_PLANS, PLAN_80, PLAN_120]


@dataclass(slots=True)
class Customer:
    telegram_user_id: int
    display_name: str
    is_admin: bool = False


@dataclass(slots=True)
class Subscription:
    customer_id: int
    plan_code: str
    status: SubscriptionStatus
    quota_gb: int
    duration_days: int
    expires_at: datetime
    used_gb: int = 0
    subscription_link: str = ""
    provisioning_seed: str = ""

    def usage_percent(self) -> float:
        if self.quota_gb <= 0:
            return 0.0
        return (self.used_gb / self.quota_gb) * 100

    def should_warn_expiry(self, now: datetime, days_before: int = 2) -> bool:
        return now >= self.expires_at - timedelta(days=days_before) and now < self.expires_at

    def should_warn_quota(self, threshold_percent: float = 85.0) -> bool:
        return self.usage_percent() >= threshold_percent and self.used_gb < self.quota_gb

    def hard_limit_reached(self, now: datetime) -> bool:
        return now >= self.expires_at or (self.quota_gb > 0 and self.used_gb >= self.quota_gb)


@dataclass(slots=True)
class Order:
    customer_id: int
    plan_code: str
    order_status: OrderStatus = OrderStatus.PENDING_PAYMENT
    payment_status: PaymentStatus = PaymentStatus.PENDING
    provisioning_status: ProvisioningStatus = ProvisioningStatus.NOT_STARTED
    notes: str | None = None
