from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column

from vpn_bot.db.base import Base


class CustomerRecord(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    telegram_user_id: Mapped[int] = mapped_column(Integer, unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(255))
    username: Mapped[str | None] = mapped_column(String(255), nullable=True)
    locale: Mapped[str] = mapped_column(String(8), default="my")
    trial_used: Mapped[bool] = mapped_column(Boolean, default=False)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)


class PlanRecord(Base):
    __tablename__ = "plans"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    name_my: Mapped[str] = mapped_column(String(255))
    name_en: Mapped[str] = mapped_column(String(255))
    duration_days: Mapped[int] = mapped_column(Integer)
    quota_gb: Mapped[int] = mapped_column(Integer)
    price_minor: Mapped[int] = mapped_column(Integer, default=0)
    currency: Mapped[str] = mapped_column(String(12), default="MMK")
    is_trial: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)


class PaymentMethodRecord(Base):
    __tablename__ = "payment_methods"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    code: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(120))
    account_name: Mapped[str] = mapped_column(String(255))
    account_number: Mapped[str] = mapped_column(String(120))
    instructions_my: Mapped[str] = mapped_column(Text, default="")
    instructions_en: Mapped[str] = mapped_column(Text, default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class OrderRecord(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    plan_code: Mapped[str] = mapped_column(String(50), index=True)
    order_status: Mapped[str] = mapped_column(String(50), index=True)
    payment_status: Mapped[str] = mapped_column(String(50), index=True)
    provisioning_status: Mapped[str] = mapped_column(String(50), index=True)
    operation: Mapped[str] = mapped_column(String(30), default="new")
    subscription_id: Mapped[int | None] = mapped_column(ForeignKey("subscriptions.id"), nullable=True, index=True)
    payment_method_id: Mapped[int | None] = mapped_column(ForeignKey("payment_methods.id"), nullable=True)
    payment_screenshot_file_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    approval_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    delivery_status: Mapped[str] = mapped_column(String(30), default="pending", index=True)
    delivery_attempts: Mapped[int] = mapped_column(Integer, default=0)
    delivery_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    delivery_next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class SubscriptionRecord(Base):
    __tablename__ = "subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    plan_code: Mapped[str] = mapped_column(String(50), index=True)
    status: Mapped[str] = mapped_column(String(50), index=True)
    quota_gb: Mapped[int] = mapped_column(Integer)
    duration_days: Mapped[int] = mapped_column(Integer)
    used_gb: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    subscription_link: Mapped[str | None] = mapped_column(Text, nullable=True)
    access_token: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True, index=True)
    source: Mapped[str | None] = mapped_column(String(16))
    plan_name: Mapped[str | None] = mapped_column(String(120))
    note: Mapped[str | None] = mapped_column(String(500))
    created_by_admin: Mapped[int | None] = mapped_column(BigInteger)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)
    revoked_by: Mapped[int | None] = mapped_column(BigInteger)
    last_resent_at: Mapped[datetime | None] = mapped_column(DateTime)
    traffic_limit_bytes: Mapped[int | None] = mapped_column(BigInteger)
    upload_bytes: Mapped[int | None] = mapped_column(BigInteger)
    download_bytes: Mapped[int | None] = mapped_column(BigInteger)
    last_online: Mapped[datetime | None] = mapped_column(DateTime)
    usage_at: Mapped[datetime | None] = mapped_column(DateTime)
    key_sync: Mapped[str | None] = mapped_column(String(32))
    provision_seed: Mapped[str | None] = mapped_column(String(36))
    cycle: Mapped[int] = mapped_column(Integer, default=1)
    disable_reason: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    @hybrid_property
    def exhausted(self) -> bool:
        """Prefer exact panel bytes. A zero cap means unlimited."""
        if self.traffic_limit_bytes is not None and self.upload_bytes is not None and self.download_bytes is not None:
            return self.traffic_limit_bytes > 0 and self.upload_bytes + self.download_bytes >= self.traffic_limit_bytes
        return self.quota_gb > 0 and self.used_gb >= self.quota_gb

    @exhausted.inplace.expression
    @classmethod
    def _exhausted_sql(cls):
        limit = func.coalesce(cls.traffic_limit_bytes, cls.quota_gb * 1024**3)
        used = func.coalesce(cls.upload_bytes + cls.download_bytes, cls.used_gb * 1024**3)
        return (limit > 0) & (used >= limit)


class NodeAccessRecord(Base):
    __tablename__ = "subscription_node_access"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    subscription_id: Mapped[int] = mapped_column(ForeignKey("subscriptions.id"), index=True)
    node_code: Mapped[str] = mapped_column(String(100), index=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    remote_client_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    config_uri: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (UniqueConstraint("subscription_id", "node_code", name="uq_subscription_node"),)


class SubscriptionNotificationRecord(Base):
    __tablename__ = "subscription_notifications"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    subscription_id: Mapped[int] = mapped_column(ForeignKey("subscriptions.id"), index=True)
    cycle: Mapped[int] = mapped_column(Integer)
    event_key: Mapped[str] = mapped_column(String(80))
    sent_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    __table_args__ = (UniqueConstraint("subscription_id", "cycle", "event_key", name="uq_subscription_notification"),)


class ProcessedUpdateRecord(Base):
    __tablename__ = "processed_updates"

    update_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    processed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class SupportSessionRecord(Base):
    __tablename__ = "support_sessions"

    telegram_user_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    issue: Mapped[str | None] = mapped_column(String(80), nullable=True)
    platform: Mapped[str | None] = mapped_column(String(40), nullable=True)
    client_app: Mapped[str | None] = mapped_column(String(80), nullable=True)
    operator: Mapped[str | None] = mapped_column(String(80), nullable=True)
    step: Mapped[str] = mapped_column(String(40), default="issue")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class AdminActionRecord(Base):
    __tablename__ = "admin_actions"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    admin_telegram_user_id: Mapped[int] = mapped_column(Integer, index=True)
    action_type: Mapped[str] = mapped_column(String(100), index=True)
    target_ref: Mapped[str] = mapped_column(String(255))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class OrderWork(Base):
    """Durable identities survive a crash between remote work and local commit."""

    __tablename__ = "order_work"
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), primary_key=True)
    seed: Mapped[str] = mapped_column(String(36))
    trial_key: Mapped[str | None] = mapped_column(String(100), unique=True)
    lease: Mapped[str | None] = mapped_column(String(36))
    until: Mapped[datetime | None] = mapped_column(DateTime)
    message_id: Mapped[int | None] = mapped_column(Integer)


class MessageExclusion(Base):
    __tablename__ = "message_exclusions"

    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), primary_key=True)
    reason: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AdminMessage(Base):
    __tablename__ = "admin_messages"

    id: Mapped[int] = mapped_column(primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(36), unique=True)
    admin_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    target_type: Mapped[str] = mapped_column(String(16))
    target: Mapped[str] = mapped_column(String(32))
    body: Mapped[str] = mapped_column(Text)
    previewed: Mapped[int] = mapped_column(Integer)
    resolved: Mapped[int] = mapped_column(Integer)
    excluded: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16))


class MessageReceipt(Base):
    __tablename__ = "message_receipts"

    send_id: Mapped[int] = mapped_column(ForeignKey("admin_messages.id"), primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), primary_key=True)
    status: Mapped[str] = mapped_column(String(16))
    telegram_message_id: Mapped[int | None] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(32))


class KeyAudit(Base):
    __tablename__ = "key_audit"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    operation_id: Mapped[str] = mapped_column(String(64), unique=True)
    admin_id: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    action: Mapped[str] = mapped_column(String(16))
    subscription_id: Mapped[int] = mapped_column(Integer, ForeignKey("subscriptions.id"))
    customer_id: Mapped[int] = mapped_column(Integer, ForeignKey("customers.id"))
    outcome: Mapped[str] = mapped_column(String(32))
    before: Mapped[dict] = mapped_column(JSON)
    after: Mapped[dict] = mapped_column(JSON)
