from __future__ import annotations

import secrets
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.db.models import (
    AdminActionRecord,
    CustomerRecord,
    NodeAccessRecord,
    OrderRecord,
    PaymentMethodRecord,
    PlanRecord,
    ProcessedUpdateRecord,
    SubscriptionNotificationRecord,
    SubscriptionRecord,
)
from vpn_bot.domain.enums import OrderStatus, PaymentStatus, ProvisioningStatus, SubscriptionStatus
from vpn_bot.domain.models import Subscription
from vpn_bot.domain.order_lifecycle import payable, pending_filter
from vpn_bot.services.payments import available


class VpnBotRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_or_create_customer(
        self,
        telegram_user_id: int,
        display_name: str,
        username: str | None = None,
        default_locale: str = "my",
    ) -> CustomerRecord:
        result = await self.session.execute(
            select(CustomerRecord).where(CustomerRecord.telegram_user_id == telegram_user_id)
        )
        customer = result.scalar_one_or_none()
        if customer is None:
            customer = CustomerRecord(
                telegram_user_id=telegram_user_id,
                display_name=display_name,
                username=username,
                locale=default_locale,
                is_admin=False,
            )
            self.session.add(customer)
        else:
            customer.display_name = display_name
            if username is not None:
                customer.username = username

        try:
            await self.session.commit()
        except IntegrityError:
            await self.session.rollback()
            customer = await self.get_customer_by_telegram_user_id(telegram_user_id)
            if customer is None:
                raise
        await self.session.refresh(customer)
        return customer

    async def get_customer_by_telegram_user_id(self, telegram_user_id: int) -> CustomerRecord | None:
        result = await self.session.execute(
            select(CustomerRecord).where(CustomerRecord.telegram_user_id == telegram_user_id)
        )
        return result.scalar_one_or_none()

    async def get_customer(self, customer_id: int) -> CustomerRecord | None:
        return await self.session.get(CustomerRecord, customer_id)

    async def create_order(self, customer_id: int, plan_code: str, notes: str | None = None) -> OrderRecord:
        order = self.add_pending_order(customer_id, plan_code, notes)
        await self.session.commit()
        await self.session.refresh(order)
        return order

    def add_pending_order(self, customer_id: int, plan_code: str, notes: str | None = None) -> OrderRecord:
        order = OrderRecord(
            customer_id=customer_id,
            plan_code=plan_code,
            order_status=OrderStatus.PENDING_PAYMENT.value,
            payment_status=PaymentStatus.PENDING.value,
            provisioning_status=ProvisioningStatus.NOT_STARTED.value,
            notes=notes,
        )
        self.session.add(order)
        return order

    async def set_customer_locale(self, telegram_user_id: int, locale: str) -> CustomerRecord | None:
        customer = await self.get_customer_by_telegram_user_id(telegram_user_id)
        if customer is None:
            return None
        customer.locale = locale
        await self.session.commit()
        await self.session.refresh(customer)
        return customer

    async def mark_trial_used(self, customer: CustomerRecord) -> None:
        customer.trial_used = True
        await self.session.commit()

    async def list_enabled_plans(self) -> list[PlanRecord]:
        result = await self.session.execute(
            select(PlanRecord).where(PlanRecord.enabled.is_(True)).order_by(PlanRecord.sort_order, PlanRecord.id)
        )
        return list(result.scalars().all())

    async def get_plan(self, code: str) -> PlanRecord | None:
        return await self.session.scalar(select(PlanRecord).where(PlanRecord.code == code))

    async def list_payment_methods(self, include_disabled: bool = False) -> list[PaymentMethodRecord]:
        statement = select(PaymentMethodRecord).where(PaymentMethodRecord.deleted_at.is_(None))
        if not include_disabled:
            statement = statement.where(PaymentMethodRecord.enabled.is_(True))
        result = await self.session.execute(statement.order_by(PaymentMethodRecord.sort_order, PaymentMethodRecord.id))
        return [m for m in result.scalars() if include_disabled or available(m)]

    async def latest_checkout(self, customer_id: int) -> OrderRecord | None:
        """Serialize checkout and proof decisions per customer inside db.session.write."""
        await self.session.get(CustomerRecord, customer_id, with_for_update=True)
        return await self.session.scalar(
            select(OrderRecord)
            .where(OrderRecord.customer_id == customer_id)
            .order_by(OrderRecord.id.desc())
            .limit(1)
            .with_for_update()
        )

    async def attach_payment_proof(self, customer_id: int, file_id: str) -> tuple[OrderRecord, str] | None:
        order = await self.latest_checkout(customer_id)
        if not order or not payable(order) or not order.payment_method_id:
            return None
        method = await self.session.get(PaymentMethodRecord, order.payment_method_id)
        if not available(method):
            return None
        order.payment_screenshot_file_id = file_id
        order.payment_status = "under_review"
        order.order_status = "payment_review"
        return order, method.display_name

    async def review_catalog(self) -> tuple[dict[int, str], dict[str, PlanRecord]]:
        rows = await self.session.execute(select(PaymentMethodRecord.id, PaymentMethodRecord.display_name))
        plans = await self.session.scalars(select(PlanRecord))
        return dict(rows.all()), {plan.code: plan for plan in plans}

    async def list_pending_payment_orders(self) -> list[OrderRecord]:
        result = await self.session.execute(
            select(OrderRecord).where(pending_filter()).order_by(OrderRecord.created_at.asc(), OrderRecord.id.asc())
        )
        return list(result.scalars().all())

    async def get_order(self, order_id: int) -> OrderRecord | None:
        return await self.session.get(OrderRecord, order_id)

    async def customer_orders(self, telegram_id, offset=0):
        rows = await self.session.execute(
            select(OrderRecord, SubscriptionRecord)
            .join(CustomerRecord, CustomerRecord.id == OrderRecord.customer_id)
            .outerjoin(
                SubscriptionRecord,
                (SubscriptionRecord.id == OrderRecord.subscription_id)
                & (SubscriptionRecord.customer_id == OrderRecord.customer_id),
            )
            .where(CustomerRecord.telegram_user_id == telegram_id)
            .order_by(OrderRecord.id.desc())
            .offset(offset)
            .limit(9)
        )
        return list(rows)

    async def get_latest_order_for_telegram_user(self, telegram_user_id: int) -> OrderRecord | None:
        result = await self.session.execute(
            select(OrderRecord)
            .join(CustomerRecord, OrderRecord.customer_id == CustomerRecord.id)
            .where(CustomerRecord.telegram_user_id == telegram_user_id)
            .order_by(OrderRecord.id.desc())
        )
        return result.scalars().first()

    async def mark_order_provisioned(self, order: OrderRecord) -> OrderRecord:
        order.payment_status = PaymentStatus.APPROVED.value
        order.order_status = OrderStatus.ACTIVE.value
        order.provisioning_status = ProvisioningStatus.PROVISIONED.value
        order.approved_at = datetime.utcnow()
        order.delivery_status = "pending"
        await self.session.commit()
        await self.session.refresh(order)
        return order

    async def mark_order_rejected(self, order: OrderRecord, notes: str | None = None) -> OrderRecord:
        order.payment_status = PaymentStatus.REJECTED.value
        order.order_status = OrderStatus.CANCELLED.value
        if notes is not None:
            order.notes = notes
        await self.session.commit()
        await self.session.refresh(order)
        return order

    async def create_subscription(self, subscription: Subscription) -> SubscriptionRecord:
        record = SubscriptionRecord(
            customer_id=subscription.customer_id,
            plan_code=subscription.plan_code,
            status=subscription.status.value
            if isinstance(subscription.status, SubscriptionStatus)
            else subscription.status,
            quota_gb=subscription.quota_gb,
            duration_days=subscription.duration_days,
            used_gb=subscription.used_gb,
            expires_at=subscription.expires_at,
            subscription_link=subscription.subscription_link,
            access_token=secrets.token_urlsafe(32),
        )
        self.session.add(record)
        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def get_subscription_by_access_token(self, token: str) -> SubscriptionRecord | None:
        return await self.session.scalar(select(SubscriptionRecord).where(SubscriptionRecord.access_token == token))

    async def get_subscription(self, subscription_id: int) -> SubscriptionRecord | None:
        return await self.session.get(SubscriptionRecord, subscription_id)

    async def set_subscription_delivery_link(self, subscription: SubscriptionRecord, link: str) -> None:
        subscription.subscription_link = link
        await self.session.commit()

    async def mark_update_processed(self, update_id: int) -> bool:
        self.session.add(ProcessedUpdateRecord(update_id=update_id))
        try:
            await self.session.commit()
        except IntegrityError:
            await self.session.rollback()
            return False
        return True

    async def mark_notification_sent(self, subscription_id: int, cycle: int, event_key: str) -> bool:
        self.session.add(
            SubscriptionNotificationRecord(subscription_id=subscription_id, cycle=cycle, event_key=event_key)
        )
        try:
            await self.session.commit()
        except IntegrityError:
            await self.session.rollback()
            return False
        return True

    async def notification_was_sent(self, subscription_id: int, cycle: int, event_key: str) -> bool:
        row = await self.session.scalar(
            select(SubscriptionNotificationRecord.id).where(
                SubscriptionNotificationRecord.subscription_id == subscription_id,
                SubscriptionNotificationRecord.cycle == cycle,
                SubscriptionNotificationRecord.event_key == event_key,
            )
        )
        return row is not None

    async def list_customers(self, limit: int = 500) -> list[CustomerRecord]:
        result = await self.session.execute(select(CustomerRecord).order_by(CustomerRecord.id.desc()).limit(limit))
        return list(result.scalars().all())

    async def list_orders(self, limit: int = 500) -> list[OrderRecord]:
        result = await self.session.execute(select(OrderRecord).order_by(OrderRecord.id.desc()).limit(limit))
        return list(result.scalars().all())

    async def list_orders_with_subscriptions(self, limit: int = 500):
        result = await self.session.execute(
            select(OrderRecord, SubscriptionRecord)
            .outerjoin(SubscriptionRecord, SubscriptionRecord.id == OrderRecord.subscription_id)
            .order_by(OrderRecord.id.desc())
            .limit(limit)
        )
        return list(result)

    async def list_subscriptions(self, limit: int = 500) -> list[SubscriptionRecord]:
        result = await self.session.execute(
            select(SubscriptionRecord).order_by(SubscriptionRecord.id.desc()).limit(limit)
        )
        return list(result.scalars().all())

    async def get_active_subscription_for_telegram_user(self, telegram_user_id: int) -> SubscriptionRecord | None:
        result = await self.session.execute(
            select(SubscriptionRecord)
            .join(CustomerRecord, SubscriptionRecord.customer_id == CustomerRecord.id)
            .where(CustomerRecord.telegram_user_id == telegram_user_id)
            .where(SubscriptionRecord.status == SubscriptionStatus.ACTIVE.value)
            .order_by(SubscriptionRecord.expires_at.desc(), SubscriptionRecord.id.desc())
        )
        return result.scalars().first()

    async def get_latest_subscription_for_telegram_user(self, telegram_user_id: int) -> SubscriptionRecord | None:
        result = await self.session.execute(
            select(SubscriptionRecord)
            .join(CustomerRecord, SubscriptionRecord.customer_id == CustomerRecord.id)
            .where(CustomerRecord.telegram_user_id == telegram_user_id)
            .where(SubscriptionRecord.status.notin_(["pending", "failed"]))
            .order_by(SubscriptionRecord.expires_at.desc(), SubscriptionRecord.id.desc())
        )
        return result.scalars().first()

    async def update_subscription_status_for_telegram_user(
        self,
        telegram_user_id: int,
        status: SubscriptionStatus,
    ) -> SubscriptionRecord | None:
        subscription = await self.get_latest_subscription_for_telegram_user(telegram_user_id)
        if subscription is None or subscription.revoked_at or subscription.key_sync:
            return None

        subscription.status = status.value
        await self.session.commit()
        await self.session.refresh(subscription)
        return subscription

    async def create_node_access(
        self,
        subscription_id: int,
        node_code: str,
        remote_client_id: str | None = None,
    ) -> NodeAccessRecord:
        record = NodeAccessRecord(
            subscription_id=subscription_id,
            node_code=node_code,
            enabled=True,
            remote_client_id=remote_client_id,
        )
        self.session.add(record)
        await self.session.commit()
        await self.session.refresh(record)
        return record

    async def list_node_access_for_subscription(self, subscription_id: int) -> list[NodeAccessRecord]:
        result = await self.session.execute(
            select(NodeAccessRecord)
            .where(NodeAccessRecord.subscription_id == subscription_id)
            .order_by(NodeAccessRecord.id.asc())
        )
        return list(result.scalars().all())

    async def log_admin_action(
        self,
        admin_telegram_user_id: int,
        action_type: str,
        target_ref: str,
        notes: str | None = None,
    ) -> AdminActionRecord:
        action = AdminActionRecord(
            admin_telegram_user_id=admin_telegram_user_id,
            action_type=action_type,
            target_ref=target_ref,
            notes=notes,
        )
        self.session.add(action)
        await self.session.commit()
        await self.session.refresh(action)
        return action
