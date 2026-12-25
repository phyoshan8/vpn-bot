from datetime import datetime
from html import escape

from aiogram import F, Router
from aiogram.types import CallbackQuery, Message

from vpn_bot.bot.keyboards import admin_menu, dashboard_keyboard
from vpn_bot.config import Settings, load_settings
from vpn_bot.db.models import CustomerRecord, OrderRecord, PlanRecord, SubscriptionRecord
from vpn_bot.db.session import make_session_factory
from vpn_bot.domain.enums import SubscriptionStatus
from vpn_bot.domain.order_lifecycle import order_view, plan_details
from vpn_bot.integrations.factory import build_provisioner
from vpn_bot.repositories import VpnBotRepository
from vpn_bot.services.fulfillment import deliver
from vpn_bot.services.order_approval import approve_order_and_provision
from vpn_bot.services.payment_rejection import reject_order_payment
from vpn_bot.services.retry_provisioning import retry_order_provisioning

router = Router(name="admin")


def _is_admin_message(message: Message, settings: Settings) -> bool:
    if message.from_user is None:
        return False
    return message.from_user.id in settings.admin_ids


def _format_pending_payment_orders(
    orders: list[OrderRecord], methods: dict[int, str] | None = None, plans: dict[str, PlanRecord] | None = None
) -> str:
    if not orders:
        return "No pending payments right now."

    lines = ["Pending payment review:"]
    for order in orders:
        plan_label, amount_minor, currency = plan_details(order.plan_code, plans)
        amount = f"{amount_minor:,} {escape(currency)}"
        view = order_view(order)
        method = methods.get(order.payment_method_id) if methods and order.payment_method_id else None
        suffix = f" · {escape(method)}" if method else ""
        lines.append(
            f"- #{order.id}: customer {order.customer_id}, {escape(plan_label)} — {amount} ({view.label}){suffix}"
        )
    lines.append("\nReply with: Approve Order <id> or Reject Order <id>")
    return "\n".join(lines)


def _numeric_id_after_prefix(text: str | None, prefix: str) -> int | None:
    if text is None:
        return None
    normalized = text.strip().lower()
    if not normalized.startswith(prefix):
        return None
    raw_id = normalized.removeprefix(prefix).strip()
    if not raw_id.isdigit():
        return None
    return int(raw_id)


def _order_id_for_approval_text(text: str | None) -> int | None:
    return _numeric_id_after_prefix(text, "approve order ")


def _order_id_for_rejection_text(text: str | None) -> int | None:
    return _numeric_id_after_prefix(text, "reject order ")


def _order_id_for_retry_text(text: str | None) -> int | None:
    return _numeric_id_after_prefix(text, "retry provisioning ")


def _telegram_id_for_customer_search_text(text: str | None) -> int | None:
    return _numeric_id_after_prefix(text, "search customer ")


def _status_update_for_text(text: str | None) -> tuple[int, SubscriptionStatus] | None:
    if text is None:
        return None
    normalized = text.strip().lower()
    commands = {
        "suspend customer ": SubscriptionStatus.SUSPENDED,
        "reactivate customer ": SubscriptionStatus.ACTIVE,
    }
    for prefix, status in commands.items():
        user_id = _numeric_id_after_prefix(normalized, prefix)
        if user_id is not None:
            return user_id, status
    return None


def _format_customer_search_result(
    customer: CustomerRecord | None,
    subscription: SubscriptionRecord | None,
) -> str:
    if customer is None:
        return "Customer not found."

    lines = [
        f"Customer: {customer.display_name}",
        f"Telegram ID: {customer.telegram_user_id}",
        f"Customer ID: {customer.id}",
    ]
    if subscription is None:
        lines.append("No active subscription found.")
    else:
        lines.extend(
            [
                f"Plan: {subscription.plan_code}",
                f"Usage: {subscription.used_gb} / {subscription.quota_gb} GB",
                f"Expires: {subscription.expires_at:%Y-%m-%d}",
                "Access link: Hidden" if subscription.subscription_link else "Access link: Not delivered yet.",
            ]
        )
    return "\n".join(lines)


def _format_subscription_status_update(
    telegram_user_id: int,
    subscription: SubscriptionRecord | None,
) -> str:
    if subscription is None:
        return f"No subscription found for customer {telegram_user_id}."
    return "\n".join(
        [
            f"Customer {telegram_user_id} subscription updated.",
            f"Plan: {subscription.plan_code}",
            f"Status: {subscription.status}",
        ]
    )


async def _deny_non_admin(message: Message) -> bool:
    if _is_admin_message(message, load_settings()):
        return False
    await message.answer("Admin access is restricted.")
    return True


async def _deliver_approved_order(bot, settings: Settings, order: OrderRecord) -> bool:
    return await deliver(make_session_factory(settings), bot, order.id)


@router.message(lambda m: m.text in {"/admin", "🛠 Admin", "🔵 Admin Dashboard", "Admin Dashboard"})
async def handle_admin(message: Message) -> None:
    if await _deny_non_admin(message):
        return
    await message.answer("Admin menu", reply_markup=admin_menu())
    keyboard = dashboard_keyboard(load_settings().public_base_url)
    if keyboard:
        await message.answer("Admin Dashboard", reply_markup=keyboard)
    else:
        await message.answer("Dashboard requires a configured public HTTPS URL. Telegram controls remain available.")


@router.message(lambda m: m.text == "Pending Payments")
async def handle_pending_payments(message: Message) -> None:
    if await _deny_non_admin(message):
        return

    settings = load_settings()
    session_factory = make_session_factory(settings)
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        orders = await repo.list_pending_payment_orders()
        methods, plans = await repo.review_catalog()

    for start in range(0, max(len(orders), 1), 8):
        await message.answer(_format_pending_payment_orders(orders[start : start + 8], methods, plans))


@router.message(lambda m: _order_id_for_approval_text(m.text) is not None)
async def handle_approve_order(message: Message) -> None:
    if await _deny_non_admin(message):
        return

    order_id = _order_id_for_approval_text(message.text)
    if order_id is None:
        return

    settings = load_settings()
    try:
        order = await approve_order_and_provision(
            session_factory=make_session_factory(settings),
            order_id=order_id,
            provisioner=build_provisioner(settings),
            now=datetime.utcnow(),
            node_codes=settings.default_node_codes,
            public_base_url=settings.subscription_base_url,
        )
    except KeyError:
        await message.answer(f"Order #{order_id} was not found.")
        return

    if order.provisioning_status != "provisioned":
        await message.answer(f"Order #{order.id}: {order.order_status}. Delivery pending or unavailable.")
        return
    delivered = await _deliver_approved_order(message.bot, settings, order)

    await message.answer(
        f"Order #{order.id} approved and provisioned.\n"
        f"Customer: {order.customer_id}\n"
        f"Plan: {order.plan_code}\n"
        f"Delivery: {'sent' if delivered else 'pending'}"
    )


@router.callback_query(F.data.startswith("admin:"))
async def handle_admin_action_callback(query: CallbackQuery) -> None:
    settings = load_settings()
    if query.from_user.id not in settings.admin_ids:
        await query.answer("Admin access is restricted.", show_alert=True)
        return
    await query.answer()
    _, action, raw_order_id = (query.data or "").split(":", 2)
    order_id = int(raw_order_id)
    if action == "approve":
        try:
            order = await approve_order_and_provision(
                make_session_factory(settings),
                order_id,
                build_provisioner(settings),
                datetime.utcnow(),
                settings.default_node_codes,
                settings.subscription_base_url,
            )
        except KeyError:
            await query.message.answer("Order not found or unavailable")
            return
        if order.provisioning_status != "provisioned":
            await query.message.answer(f"Order #{order.id}: {order.order_status}. Check status before retrying.")
            return
        delivered = await _deliver_approved_order(query.bot, settings, order)
        await query.message.edit_text(f"✅ Order #{order_id} approved\nDelivery: {'sent' if delivered else 'pending'}")
    elif action == "reject":
        try:
            await reject_order_payment(make_session_factory(settings), order_id, "Rejected by admin from Telegram")
        except KeyError:
            await query.message.answer("Order not found or unavailable")
            return
        await query.message.edit_text(f"❌ Order #{order_id} rejected")


@router.message(lambda m: _order_id_for_rejection_text(m.text) is not None)
async def handle_reject_order(message: Message) -> None:
    if await _deny_non_admin(message):
        return

    order_id = _order_id_for_rejection_text(message.text)
    if order_id is None:
        return

    settings = load_settings()
    try:
        order = await reject_order_payment(
            session_factory=make_session_factory(settings),
            order_id=order_id,
            notes="Rejected by admin from Telegram",
        )
    except KeyError:
        await message.answer(f"Order #{order_id} was not found.")
        return

    await message.answer(f"Order #{order.id} rejected.")


@router.message(lambda m: _order_id_for_retry_text(m.text) is not None)
async def handle_retry_provisioning_by_id(message: Message) -> None:
    if await _deny_non_admin(message):
        return

    order_id = _order_id_for_retry_text(message.text)
    if order_id is None:
        return

    settings = load_settings()
    try:
        order = await retry_order_provisioning(
            session_factory=make_session_factory(settings),
            order_id=order_id,
            provisioner=build_provisioner(settings),
            now=datetime.utcnow(),
            node_codes=settings.default_node_codes,
            public_base_url=settings.subscription_base_url,
        )
    except KeyError:
        await message.answer(f"Order #{order_id} was not found.")
        return

    if order.provisioning_status == "provisioned":
        await _deliver_approved_order(message.bot, settings, order)
    await message.answer(
        f"Order #{order.id} provisioning retried.\nStatus: {order.provisioning_status}\nPlan: {order.plan_code}"
    )


@router.message(lambda m: _telegram_id_for_customer_search_text(m.text) is not None)
async def handle_search_customer_by_id(message: Message) -> None:
    if await _deny_non_admin(message):
        return

    telegram_user_id = _telegram_id_for_customer_search_text(message.text)
    if telegram_user_id is None:
        return

    settings = load_settings()
    session_factory = make_session_factory(settings)
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        customer = await repo.get_customer_by_telegram_user_id(telegram_user_id)
        subscription = await repo.get_active_subscription_for_telegram_user(telegram_user_id)

    await message.answer(_format_customer_search_result(customer, subscription))


@router.message(lambda m: _status_update_for_text(m.text) is not None)
async def handle_subscription_status_update(message: Message) -> None:
    if await _deny_non_admin(message):
        return

    update = _status_update_for_text(message.text)
    if update is None:
        return
    telegram_user_id, status = update

    settings = load_settings()
    session_factory = make_session_factory(settings)
    async with session_factory() as session:
        repo = VpnBotRepository(session)
        subscription = await repo.update_subscription_status_for_telegram_user(
            telegram_user_id=telegram_user_id,
            status=status,
        )

    await message.answer(_format_subscription_status_update(telegram_user_id, subscription))


@router.message(lambda m: m.text == "Search Customer")
async def handle_search_customer(message: Message) -> None:
    if await _deny_non_admin(message):
        return
    await message.answer("Reply with: Search Customer <telegram_id>")


@router.message(lambda m: m.text == "Retry Provisioning")
async def handle_retry_provisioning(message: Message) -> None:
    if await _deny_non_admin(message):
        return
    await message.answer("Reply with: Retry Provisioning <order_id>")


@router.message(lambda m: m.text == "Resend Access")
async def handle_resend_access(message: Message) -> None:
    if await _deny_non_admin(message):
        return
    await message.answer("Reply with: Resend Access <order_id>")


@router.message(lambda m: _numeric_id_after_prefix(m.text, "resend access ") is not None)
async def resend_access(message: Message):
    if await _deny_non_admin(message):
        return
    order_id = _numeric_id_after_prefix(message.text, "resend access ")
    try:
        sent = await deliver(make_session_factory(load_settings()), message.bot, order_id, resend=True)
    except KeyError:
        sent = False
    await message.answer("Access sent." if sent else "Delivery unavailable. Check the order.")
