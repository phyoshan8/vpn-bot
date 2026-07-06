from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vpn_bot.db.models import AdminActionRecord, CustomerRecord, NodeAccessRecord, OrderRecord, SubscriptionRecord
from vpn_bot.domain.enums import OrderStatus, PaymentStatus, ProvisioningStatus, SubscriptionStatus
from vpn_bot.domain.models import Subscription


class VpnBotRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_or_create_customer(self, telegram_user_id: int, display_name: str) -> CustomerRecord:
        result = await self.session.execute(
            select(CustomerRecord).where(CustomerRecord.telegram_user_id == telegram_user_id)
        )
        customer = result.scalar_one_or_none()
        if customer is None:
            customer = CustomerRecord(
                telegram_user_id=telegram_user_id,
                display_name=display_name,
                is_admin=False,
            )
            self.session.add(customer)
        else:
            customer.display_name = display_name

        await self.session.commit()
        await self.session.refresh(customer)
        return customer

    async def get_customer_by_telegram_user_id(self, telegram_user_id: int) -> CustomerRecord | None:
        result = await self.session.execute(
            select(CustomerRecord).where(CustomerRecord.telegram_user_id == telegram_user_id)
        )
        return result.scalar_one_or_none()

    async def create_order(self, customer_id: int, plan_code: str, notes: str | None = None) -> OrderRecord:
        order = OrderRecord(
            customer_id=customer_id,
            plan_code=plan_code,
            order_status=OrderStatus.PENDING_PAYMENT.value,
            payment_status=PaymentStatus.PENDING.value,
            provisioning_status=ProvisioningStatus.NOT_STARTED.value,
            notes=notes,
        )
        self.session.add(order)
        await self.session.commit()
        await self.session.refresh(order)
        return order

    async def list_pending_payment_orders(self) -> list[OrderRecord]:
        result = await self.session.execute(
            select(OrderRecord)
            .where(OrderRecord.payment_status == PaymentStatus.PENDING.value)
            .order_by(OrderRecord.created_at.asc(), OrderRecord.id.asc())
        )
        return list(result.scalars().all())

    async def get_order(self, order_id: int) -> OrderRecord | None:
        return await self.session.get(OrderRecord, order_id)

    async def mark_order_provisioned(self, order: OrderRecord) -> OrderRecord:
        order.payment_status = PaymentStatus.APPROVED.value
        order.order_status = OrderStatus.ACTIVE.value
        order.provisioning_status = ProvisioningStatus.PROVISIONED.value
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
            status=subscription.status.value if isinstance(subscription.status, SubscriptionStatus) else subscription.status,
            quota_gb=subscription.quota_gb,
            duration_days=subscription.duration_days,
            used_gb=subscription.used_gb,
            expires_at=subscription.expires_at,
            subscription_link=subscription.subscription_link,
        )
        self.session.add(record)
        await self.session.commit()
        await self.session.refresh(record)
        return record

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
            .order_by(SubscriptionRecord.expires_at.desc(), SubscriptionRecord.id.desc())
        )
        return result.scalars().first()

    async def update_subscription_status_for_telegram_user(
        self,
        telegram_user_id: int,
        status: SubscriptionStatus,
    ) -> SubscriptionRecord | None:
        subscription = await self.get_latest_subscription_for_telegram_user(telegram_user_id)
        if subscription is None:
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
