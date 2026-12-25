"""Order-scoped claims. Never hold a write transaction across network calls."""

import asyncio
import logging
from datetime import datetime, timedelta
from html import escape
from uuid import uuid4

from sqlalchemy import select

from vpn_bot.bot.display import plan_name
from vpn_bot.config import canonical_subscription_link, load_settings
from vpn_bot.db.models import CustomerRecord, OrderRecord, OrderWork, SubscriptionRecord
from vpn_bot.db.session import write


async def reserve_trial(factory, telegram_id, code, admin_ids, callback_id):
    async def reserve(session):
        customer = await session.scalar(
            select(CustomerRecord).where(CustomerRecord.telegram_user_id == telegram_id).with_for_update()
        )
        admin = telegram_id in admin_ids
        if customer.trial_used and not admin:
            return None
        key = f"admin:{telegram_id}:{callback_id}" if admin else f"user:{telegram_id}"
        existing = await session.scalar(select(OrderWork).where(OrderWork.trial_key == key))
        if existing:
            previous = await session.get(OrderRecord, existing.order_id, with_for_update=True)
            if previous.delivery_status != "failed" or existing.lease or not previous.subscription_id:
                return existing.order_id
            sub = await session.get(SubscriptionRecord, previous.subscription_id)
            if not sub or sub.expires_at > datetime.utcnow():
                return existing.order_id
            # No successful delivery and the failed key has expired. Keep the full order history.
            existing.trial_key = f"expired:{existing.order_id}"
            await session.flush()
        # Admin retries also resume an unfinished trial, even with a fresh tap.
        if admin:
            unfinished = await session.scalar(
                select(OrderRecord.id)
                .join(OrderWork)
                .where(
                    OrderRecord.customer_id == customer.id,
                    OrderWork.trial_key.startswith(f"admin:{telegram_id}:"),
                    OrderRecord.delivery_status != "delivered",
                )
            )
            if unfinished:
                return unfinished
        order = OrderRecord(
            customer_id=customer.id,
            plan_code=code,
            operation="trial",
            payment_status="approved",
            order_status="payment_approved",
            provisioning_status="not_started",
        )
        session.add(order)
        await session.flush()
        session.add(OrderWork(order_id=order.id, seed=str(uuid4()), trial_key=key))
        return order.id

    return await write(factory, reserve)


async def locked_order(session, order_id):
    order = await session.get(OrderRecord, order_id, with_for_update=True)
    if order is None:
        raise KeyError(order_id)
    work = await session.get(OrderWork, order_id)
    if work is None:
        work = OrderWork(order_id=order_id, seed=str(uuid4()))
        session.add(work)
    return order, work


def acquire(work):
    now = datetime.utcnow()
    if work.lease and work.until > now:
        return None
    work.lease = str(uuid4())
    work.until = now + timedelta(minutes=3)
    return work.lease


async def deliver(factory, bot, order_id, *, resend=False):
    async def claim(session):
        order, work = await locked_order(session, order_id)
        if order.provisioning_status != "provisioned" or order.order_status != "active":
            return False
        if order.delivery_status == "delivered" and not resend:
            return True
        sub = await session.get(SubscriptionRecord, order.subscription_id)
        customer = await session.get(CustomerRecord, order.customer_id)
        if (
            not sub
            or not customer
            or sub.customer_id != customer.id
            or not sub.subscription_link
            or sub.status not in {"trial", "active"}
            or sub.expires_at <= datetime.utcnow()
        ):
            return False
        link = canonical_subscription_link(
            sub.subscription_link, load_settings().subscription_base_url, sub.access_token
        )
        if link != sub.subscription_link:
            sub.subscription_link = link
        lease = acquire(work)
        if not lease:
            return False
        title = "VPN အသုံးပြုနိုင်ပါပြီ" if customer.locale == "my" else "VPN package activated"
        text = (
            f"✅ <b>{title}</b>\n📦 {plan_name(sub.plan_code, customer.locale, sub)}\n📊 {sub.quota_gb} GB\n"
            f"⏳ {sub.expires_at:%Y-%m-%d}\n<code>{escape(link)}</code>"
        )
        return lease, customer.telegram_user_id, text

    outcome = await write(factory, claim)
    if isinstance(outcome, bool):
        return outcome
    lease, recipient, text = outcome
    try:
        message = await asyncio.wait_for(bot.send_message(recipient, text), timeout=25)
        if not getattr(message, "message_id", None):
            raise ValueError("Missing Telegram receipt")
        error = None
    except Exception as exc:
        error = type(exc).__name__
        logging.warning("Delivery failed order=%s category=%s", order_id, error)

    async def finish(session):
        order, work = await locked_order(session, order_id)
        if work.lease != lease:
            return False
        work.lease = None
        order.delivery_attempts += 1
        order.delivery_error = error
        if error:
            if order.delivery_status != "delivered":
                order.delivery_status = "failed"
            return False
        work.message_id = getattr(message, "message_id", None)
        order.delivery_status = "delivered"
        if work.trial_key and work.trial_key.startswith("user:"):
            customer = await session.get(CustomerRecord, order.customer_id)
            customer.trial_used = True
        return True

    return await write(factory, finish)
