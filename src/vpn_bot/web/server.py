from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
import urllib.parse
from datetime import datetime
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.types import Update
from aiohttp import web
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from vpn_bot.bot.display import yangon
from vpn_bot.bot.handlers.customer import ACCOUNT_CALLBACKS, is_account
from vpn_bot.bot.handlers.history import is_history
from vpn_bot.config import Settings
from vpn_bot.db.models import (
    AdminActionRecord,
    CustomerRecord,
    NodeAccessRecord,
    OrderRecord,
    PaymentMethodRecord,
    PlanRecord,
    ProcessedUpdateRecord,
    SubscriptionRecord,
)
from vpn_bot.db.session import make_session_factory
from vpn_bot.domain.enums import SubscriptionStatus
from vpn_bot.domain.order_lifecycle import order_view, plan_details
from vpn_bot.integrations.factory import build_provisioner
from vpn_bot.repositories import VpnBotRepository, pending_filter
from vpn_bot.services.admin_messages import MessageError, Messenger, history
from vpn_bot.services.customer_segments import SEGMENTS, customer_page
from vpn_bot.services.fulfillment import deliver
from vpn_bot.services.order_approval import approve_order_and_provision
from vpn_bot.services.payment_rejection import reject_order_payment
from vpn_bot.services.payments import configured
from vpn_bot.web.auth import authenticated_admin
from vpn_bot.web.keys import install_key_routes

ADMIN_KEY = web.RequestKey("admin_id", int) if hasattr(web, "RequestKey") else "admin_id"
SETTINGS_KEY = web.AppKey("settings", Settings)
MESSENGER_KEY = web.AppKey("messenger", Messenger)
BOT_KEY = web.AppKey("bot", Bot)
DISPATCHER_KEY = web.AppKey("dispatcher", Dispatcher)
WEB_ROOT = Path(__file__).with_name("static")
VPN_SUBSCRIPTION_HOST = "vpn.pyaephyoshan.it.com"
ADMIN_HOST = "admin-api.pyaephyoshan.it.com"
_SUB_REQUESTS: dict[str, list[float]] = {}
_MINIAPP_REQUESTS: dict[str, list[float]] = {}


def _json(payload: dict | list, status: int = 200) -> web.Response:
    return web.json_response(payload, status=status)


def _telegram_init_data(init_data: str, token: str, now: int | None = None) -> dict | None:
    """Verify Telegram WebApp initData; never trust user/order fields from the client."""
    if not init_data or not token:
        return None
    values = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
    received = values.pop("hash", "")
    auth_date = values.get("auth_date", "")
    if not received or not auth_date or not auth_date.isdigit():
        return None
    now = int(time.time()) if now is None else now
    if now - int(auth_date) > 300 or int(auth_date) > now + 30:
        return None
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    check = "\n".join(f"{key}={values[key]}" for key in sorted(values))
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, received):
        return None
    try:
        user = json.loads(values.get("user", "{}"))
        user_id = int(user["id"])
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None
    return {"user_id": user_id, "query_id": values.get("query_id", "")}


def _no_store(response: web.Response) -> web.Response:
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


@web.middleware
async def admin_auth_middleware(request: web.Request, handler):
    if not request.path.startswith("/admin-api/") or request.path == "/admin-api/health":
        return await handler(request)
    settings: Settings = request.app[SETTINGS_KEY]
    admin_id = authenticated_admin(request.headers.get("Authorization", ""), settings)
    if admin_id is None:
        return _json({"ok": False, "error": "unauthorized"}, 401)
    request[ADMIN_KEY] = admin_id
    try:
        response = await handler(request)
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        return response
    except OperationalError:
        return _json({"ok": False, "error": "database_temporarily_unavailable"}, 503)


@web.middleware
async def security_headers_middleware(request: web.Request, handler):
    host = request.host.split(":", 1)[0].lower()
    if host in {VPN_SUBSCRIPTION_HOST, ADMIN_HOST}:
        if host == VPN_SUBSCRIPTION_HOST and not request.path.startswith("/sub/"):
            raise web.HTTPNotFound()
        if host == ADMIN_HOST and request.path.startswith("/sub/"):
            raise web.HTTPPermanentRedirect(
                f"https://{VPN_SUBSCRIPTION_HOST}{request.path}"
                + (f"?{request.query_string}" if request.query_string else "")
            )
    if host == VPN_SUBSCRIPTION_HOST and request.path.startswith("/sub/"):
        now = time.monotonic()
        bucket = [stamp for stamp in _SUB_REQUESTS.get(request.remote or "unknown", []) if now - stamp < 60]
        if len(bucket) >= 30:
            raise web.HTTPTooManyRequests(headers={"Retry-After": "60"})
        bucket.append(now)
        _SUB_REQUESTS[request.remote or "unknown"] = bucket
    try:
        response = await handler(request)
    except web.HTTPException as exc:
        response = exc
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    frameable_miniapp = request.path == "/admin" or request.path.startswith("/admin/")
    frameable_miniapp = frameable_miniapp or request.path.startswith("/payment-miniapp/")
    if frameable_miniapp:
        response.headers.setdefault(
            "Content-Security-Policy",
            "frame-ancestors https://web.telegram.org https://*.telegram.org",
        )
    else:
        response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    return response


async def webhook(request: web.Request) -> web.Response:
    settings: Settings = request.app[SETTINGS_KEY]
    if not settings.webhook_secret or request.headers.get("X-Telegram-Bot-Api-Secret-Token") != settings.webhook_secret:
        raise web.HTTPForbidden()
    try:
        update = Update.model_validate(await request.json())
    except (ValueError, json.JSONDecodeError):
        raise web.HTTPBadRequest() from None
    session_factory = make_session_factory(settings)
    # Allow retry if even the fallback reply fails. Trial delivery has a separate durable claim.
    retryable = (update.message and (is_history(update.message.text) or is_account(update.message.text))) or (
        update.callback_query
        and (
            update.callback_query.data in ACCOUNT_CALLBACKS
            or (update.callback_query.data or "").split(":")[0] in {"orders", "my_orders"}
        )
    )
    if retryable:
        try:
            async with session_factory() as session:
                if await session.get(ProcessedUpdateRecord, update.update_id):
                    return web.Response(text="duplicate")
        except OperationalError:
            pass
    else:
        async with session_factory() as session:
            if not await VpnBotRepository(session).mark_update_processed(update.update_id):
                return web.Response(text="duplicate")
    await request.app[DISPATCHER_KEY].feed_update(request.app[BOT_KEY], update)
    if retryable:
        async with session_factory() as session:
            await VpnBotRepository(session).mark_update_processed(update.update_id)
    return web.Response(text="ok")


async def health(request: web.Request) -> web.Response:
    settings: Settings = request.app[SETTINGS_KEY]
    return _json({"ok": True, "database": True, "provisioner": settings.provisioner, "mode": settings.update_mode})


async def summary(request: web.Request) -> web.Response:
    settings: Settings = request.app[SETTINGS_KEY]
    async with make_session_factory(settings)() as session:
        pending = await session.scalar(select(func.count()).select_from(OrderRecord).where(pending_filter()))
        customers = await session.scalar(select(func.count()).select_from(CustomerRecord))
        active = await session.scalar(
            select(func.count())
            .select_from(SubscriptionRecord)
            .where(SubscriptionRecord.status == SubscriptionStatus.ACTIVE.value)
        )
        return _json(
            {"ok": True, "pending_payments": pending or 0, "customers": customers or 0, "active_clients": active or 0}
        )


def _order_payload(
    order: OrderRecord, subscription: SubscriptionRecord | None = None, plans: dict[str, PlanRecord] | None = None
) -> dict:
    view = order_view(order, subscription=subscription)
    plan_label, amount_minor, currency = plan_details(order.plan_code, plans)
    return {
        "id": order.id,
        "customer_id": order.customer_id,
        "plan_code": order.plan_code,
        "plan_label": plan_label,
        "amount_minor": amount_minor,
        "amount_display": f"{amount_minor:,} {currency}",
        "currency": currency,
        "order_status": order.order_status,
        "payment_status": order.payment_status,
        "provisioning_status": order.provisioning_status,
        "delivery_status": order.delivery_status,
        "has_screenshot": bool(order.payment_screenshot_file_id),
        "created_at": order.created_at.isoformat() + "Z",
        "actionable": view.actionable,
        "pending": view.actionable,
        "lifecycle": view.lifecycle.value,
        "status_label": view.label,
    }


async def orders(request: web.Request) -> web.Response:
    settings: Settings = request.app[SETTINGS_KEY]
    async with make_session_factory(settings)() as session:
        repo = VpnBotRepository(session)
        rows = await repo.list_orders_with_subscriptions()
        methods, plans = await repo.review_catalog()
        customer_ids = {order.customer_id for order, _ in rows}
        customers = {
            customer.id: customer
            for customer in await session.scalars(select(CustomerRecord).where(CustomerRecord.id.in_(customer_ids)))
        }
        return _json(
            {
                "ok": True,
                "orders": [
                    {
                        **_order_payload(order, subscription, plans),
                        "payment_method": methods.get(order.payment_method_id),
                        "customer": {
                            "id": customers[order.customer_id].id,
                            "username": customers[order.customer_id].username,
                            "telegram_user_id": customers[order.customer_id].telegram_user_id,
                        }
                        if order.customer_id in customers
                        else None,
                    }
                    for order, subscription in rows
                ],
            }
        )


async def customers(request: web.Request) -> web.Response:
    params = request.query
    segment = params.get("segment", "")
    search = params.get("q", "").strip()
    page = params.get("page", "1")
    if (
        (segment and segment not in SEGMENTS)
        or len(search) > 100
        or not page.isdecimal()
        or len(page) > 8
        or int(page) < 1
    ):
        return _json({"ok": False, "error": "Invalid customer filters."}, 400)
    async with make_session_factory(request.app[SETTINGS_KEY])() as session:
        return _json(
            await customer_page(session, search=search, segment=segment, soon=params.get("soon") == "1", page=int(page))
        )


async def message_action(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except (ValueError, RecursionError):
        body = None
    if not isinstance(body, dict):
        return _json({"ok": False, "error": "Invalid message request."}, 400)
    service = request.app[MESSENGER_KEY]
    try:
        if request.match_info["action"] == "preview":
            return _json(await service.preview(request[ADMIN_KEY], body))
        return _json(await service.submit(request[ADMIN_KEY], body), 202)
    except MessageError as exc:
        return _json({"ok": False, "error": exc.message}, exc.status)
    except SQLAlchemyError:
        # A statement error could include message text or the idempotency key.
        return _json({"ok": False, "error": "Message database unavailable. Check history."}, 503)


async def message_history(request: web.Request) -> web.Response:
    send_id = request.match_info.get("send_id")
    async with make_session_factory(request.app[SETTINGS_KEY])() as session:
        messages = await history(session, int(send_id) if send_id else None)
    if send_id and not messages:
        return _json({"ok": False, "error": "Message not found."}, 404)
    return _json({"ok": True, "messages": messages})


async def clients(request: web.Request) -> web.Response:
    settings: Settings = request.app[SETTINGS_KEY]
    async with make_session_factory(settings)() as session:
        rows = await VpnBotRepository(session).list_subscriptions()
        return _json(
            {
                "ok": True,
                "clients": [
                    {
                        "id": row.id,
                        "customer_id": row.customer_id,
                        "plan_code": row.plan_code,
                        "status": row.status,
                        "used_gb": row.used_gb,
                        "quota_gb": row.quota_gb,
                        "expires_at": yangon(row.expires_at).isoformat(),
                    }
                    for row in rows
                ],
            }
        )


async def actions(request: web.Request) -> web.Response:
    settings: Settings = request.app[SETTINGS_KEY]
    async with make_session_factory(settings)() as session:
        result = await session.execute(select(AdminActionRecord).order_by(AdminActionRecord.id.desc()).limit(200))
        rows = result.scalars().all()
        return _json(
            {
                "ok": True,
                "actions": [
                    {
                        "id": row.id,
                        "admin_id": row.admin_telegram_user_id,
                        "action": row.action_type,
                        "target": row.target_ref,
                        "notes": row.notes,
                        "created_at": row.created_at.isoformat(),
                    }
                    for row in rows
                ],
            }
        )


async def payment_methods(request: web.Request) -> web.Response:
    settings: Settings = request.app[SETTINGS_KEY]
    async with make_session_factory(settings)() as session:
        rows = await VpnBotRepository(session).list_payment_methods(include_disabled=True)
        return _json(
            {
                "ok": True,
                "payment_methods": [
                    {
                        "id": row.id,
                        "code": row.code,
                        "display_name": row.display_name,
                        "account_name": row.account_name,
                        "account_number": row.account_number,
                        "enabled": row.enabled,
                        "configured": configured(row),
                        "sort_order": row.sort_order,
                    }
                    for row in rows
                ],
            }
        )


async def create_payment_method(request: web.Request) -> web.Response:
    settings: Settings = request.app[SETTINGS_KEY]
    body = await request.json()
    required = [str(body.get(key) or "").strip() for key in ("display_name", "account_name", "account_number")]
    if not all(required):
        return _json({"ok": False, "error": "required_fields_missing"}, 400)
    async with make_session_factory(settings)() as session:
        record = PaymentMethodRecord(
            code=str(body.get("code") or f"custom-{secrets.token_hex(4)}")[:80],
            display_name=required[0][:120],
            account_name=required[1][:255],
            account_number=required[2][:120],
            instructions_my=str(body.get("instructions_my", ""))[:1000],
            instructions_en=str(body.get("instructions_en", ""))[:1000],
            enabled=True,
            sort_order=int(body.get("sort_order", 100)),
        )
        if not configured(record):
            return _json({"ok": False, "error": "payment_details_incomplete"}, 400)
        session.add(record)
        await session.commit()
        await session.refresh(record)
        await VpnBotRepository(session).log_admin_action(request[ADMIN_KEY], "create", f"payment:{record.id}")
    return _json({"ok": True, "id": record.id}, 201)


async def update_payment_method(request: web.Request) -> web.Response:
    settings: Settings = request.app[SETTINGS_KEY]
    method_id = int(request.match_info["method_id"])
    body = await request.json()
    async with make_session_factory(settings)() as session:
        record = await session.get(PaymentMethodRecord, method_id)
        if record is None or record.deleted_at is not None:
            return _json({"ok": False, "error": "payment_method_not_found"}, 404)
        for key, limit in (
            ("display_name", 120),
            ("account_name", 255),
            ("account_number", 120),
            ("instructions_my", 1000),
            ("instructions_en", 1000),
        ):
            if key in body:
                setattr(record, key, str(body[key] or "").strip()[:limit])
        if "enabled" in body:
            if not isinstance(body["enabled"], bool):
                return _json({"ok": False, "error": "invalid_enabled_flag"}, 400)
            record.enabled = body["enabled"]
        if "sort_order" in body:
            record.sort_order = int(body["sort_order"])
        if body.get("remove"):
            record.enabled = False
            record.deleted_at = datetime.utcnow()
        if record.enabled and not configured(record):
            return _json({"ok": False, "error": "payment_details_incomplete"}, 400)
        await session.commit()
        await VpnBotRepository(session).log_admin_action(request[ADMIN_KEY], "update", f"payment:{method_id}")
    return _json({"ok": True})


async def set_client_status(request: web.Request) -> web.Response:
    settings: Settings = request.app[SETTINGS_KEY]
    subscription_id = int(request.match_info["subscription_id"])
    enabled = request.match_info["action"] == "enable"
    async with make_session_factory(settings)() as session:
        subscription = await session.get(SubscriptionRecord, subscription_id)
        if subscription is None:
            return _json({"ok": False, "error": "subscription_not_found"}, 404)
        if subscription.revoked_at or subscription.key_sync:
            return _json({"ok": False, "error": "Use Keys to manage this subscription."}, 409)
        nodes = (
            (await session.execute(select(NodeAccessRecord).where(NodeAccessRecord.subscription_id == subscription_id)))
            .scalars()
            .all()
        )
        try:
            await build_provisioner(settings).set_subscription_enabled(
                [node.remote_client_id for node in nodes if node.remote_client_id], enabled
            )
        except Exception:
            return _json({"ok": False, "error": "provisioner_update_failed"}, 409)
        subscription.status = SubscriptionStatus.ACTIVE.value if enabled else SubscriptionStatus.SUSPENDED.value
        subscription.disable_reason = None if enabled else "admin"
        for node in nodes:
            node.enabled = enabled
        await session.commit()
        await VpnBotRepository(session).log_admin_action(
            request[ADMIN_KEY], "enable" if enabled else "disable", f"subscription:{subscription_id}"
        )
    return _json({"ok": True})


async def payment_screenshot(request: web.Request) -> web.StreamResponse:
    settings: Settings = request.app[SETTINGS_KEY]
    order_id = int(request.match_info["order_id"])
    async with make_session_factory(settings)() as session:
        order = await session.get(OrderRecord, order_id)
    if order is None or not order.payment_screenshot_file_id:
        raise web.HTTPNotFound()
    try:
        telegram_file = await request.app[BOT_KEY].get_file(order.payment_screenshot_file_id)
        data = await request.app[BOT_KEY].download_file(telegram_file.file_path)
        body = data.read(5 * 1024 * 1024 + 1)
    except Exception as exc:
        raise web.HTTPNotFound() from exc
    if len(body) > 5 * 1024 * 1024:
        raise web.HTTPRequestEntityTooLarge(max_size=5 * 1024 * 1024, actual_size=len(body))
    signatures = (
        (b"\xff\xd8\xff", "image/jpeg"),
        (b"\x89PNG\r\n\x1a\n", "image/png"),
        (b"GIF87a", "image/gif"),
        (b"GIF89a", "image/gif"),
        (b"RIFF", "image/webp"),
    )
    content_type = next((kind for signature, kind in signatures if body.startswith(signature)), None)
    if content_type is None or (content_type == "image/webp" and body[8:12] != b"WEBP"):
        raise web.HTTPUnsupportedMediaType()
    return web.Response(
        body=body,
        content_type=content_type,
        headers={
            "Cache-Control": "private, no-store",
            "Content-Disposition": "inline",
            "X-Content-Type-Options": "nosniff",
        },
    )


async def _deliver_order(request: web.Request, order_id: int, *, resend=False) -> bool:
    try:
        return await deliver(
            make_session_factory(request.app[SETTINGS_KEY]), request.app[BOT_KEY], order_id, resend=resend
        )
    except KeyError:
        return False


async def approve_order(request: web.Request) -> web.Response:
    settings: Settings = request.app[SETTINGS_KEY]
    order_id = int(request.match_info["order_id"])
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
        return _json({"ok": False, "error": "order_not_found"}, 404)
    if order.provisioning_status != "provisioned" or not order.subscription_id:
        return _json(
            {
                "ok": False,
                "error": (
                    "Provisioning did not complete. The order remains retryable; "
                    "check the VPN panel and tap Retry provisioning."
                ),
                "retryable": order.payment_status == "approved"
                and order.provisioning_status in {"retrying", "not_started"},
                "order": _order_payload(order),
            },
            409,
        )
    delivered = await _deliver_order(request, order_id)
    async with make_session_factory(settings)() as session:
        repo = VpnBotRepository(session)
        await repo.log_admin_action(request[ADMIN_KEY], "approve", f"order:{order_id}")
        order = await repo.get_order(order_id)
    return _json({"ok": True, "delivered": delivered, "order": _order_payload(order)})


async def resend_order(request: web.Request) -> web.Response:
    order_id = int(request.match_info["order_id"])
    delivered = await _deliver_order(request, order_id, resend=True)
    if not delivered:
        return _json({"ok": False, "error": "delivery_failed"}, 409)
    settings: Settings = request.app[SETTINGS_KEY]
    async with make_session_factory(settings)() as session:
        await VpnBotRepository(session).log_admin_action(request[ADMIN_KEY], "resend", f"order:{order_id}")
    return _json({"ok": True, "delivered": True})


async def reject_order(request: web.Request) -> web.Response:
    settings: Settings = request.app[SETTINGS_KEY]
    order_id = int(request.match_info["order_id"])
    body = await request.json() if request.can_read_body else {}
    try:
        order = await reject_order_payment(
            make_session_factory(settings), order_id, str(body.get("reason", "Rejected by admin"))[:500]
        )
    except KeyError:
        return _json({"ok": False, "error": "order_not_found"}, 404)
    async with make_session_factory(settings)() as session:
        repo = VpnBotRepository(session)
        customer = await repo.get_customer(order.customer_id)
        if customer:
            await request.app[BOT_KEY].send_message(
                customer.telegram_user_id,
                f"❌ Order #{order_id} was rejected. Please contact support if this is unexpected.",
            )
        await repo.log_admin_action(request[ADMIN_KEY], "reject", f"order:{order_id}")
    return _json({"ok": True, "order": _order_payload(order)})


async def subscription_feed(request: web.Request) -> web.Response:
    token = request.match_info["token"]
    settings: Settings = request.app[SETTINGS_KEY]
    async with make_session_factory(settings)() as session:
        subscription = await VpnBotRepository(session).get_subscription_by_access_token(token)
        if (
            subscription is None
            or subscription.revoked_at
            or subscription.exhausted
            or subscription.expires_at <= datetime.utcnow()
            or subscription.status
            not in {
                SubscriptionStatus.ACTIVE.value,
                SubscriptionStatus.TRIAL.value,
            }
        ):
            raise web.HTTPNotFound()
        result = await session.execute(
            select(NodeAccessRecord)
            .where(NodeAccessRecord.subscription_id == subscription.id, NodeAccessRecord.enabled.is_(True))
            .order_by(NodeAccessRecord.id)
        )
        configs = [row.config_uri for row in result.scalars().all() if row.config_uri]
    encoded = base64.b64encode("\n".join(configs).encode()).decode()
    return web.Response(
        text=encoded,
        content_type="text/plain",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0", "Pragma": "no-cache"},
    )


async def payment_miniapp(request: web.Request) -> web.Response:
    order_id = request.match_info["order_id"]
    html = (WEB_ROOT / "payment.html").read_text(encoding="utf-8").replace("__ORDER_ID__", order_id)
    return _no_store(web.Response(text=html, content_type="text/html", charset="utf-8"))


async def payment_miniapp_asset(request: web.Request) -> web.Response:
    asset = request.match_info["asset"]
    if asset not in {"kbz.png", "wave.png", "aya.png"}:
        raise web.HTTPNotFound()
    return _no_store(web.FileResponse(WEB_ROOT / "payment-logos" / asset))


async def payment_miniapp_methods(request: web.Request) -> web.Response:
    settings: Settings = request.app[SETTINGS_KEY]
    verified = _telegram_init_data(request.headers.get("X-Telegram-Init-Data", ""), settings.telegram_token)
    if not verified:
        return _json({"ok": False, "error": "invalid_init_data"}, 401)
    async with make_session_factory(settings)() as session:
        customer = await session.scalar(
            select(CustomerRecord).where(CustomerRecord.telegram_user_id == verified["user_id"])
        )
        order = await session.get(OrderRecord, int(request.match_info["order_id"]))
        if not customer or not order or order.customer_id != customer.id:
            return _json({"ok": False, "error": "order_unavailable"}, 404)
        methods = await VpnBotRepository(session).list_payment_methods()
        def logo(code: str) -> str | None:
            normalized = code.casefold().replace("_", "").replace("-", "").replace(" ", "")
            family = {"kbz": "kbz", "kbzpay": "kbz", "wave": "wave", "wavemoney": "wave",
                      "aya": "aya", "ayapay": "aya"}.get(normalized)
            return f"/miniapp/payment/assets/{family}.png" if family else None
        return _no_store(_json({"ok": True, "methods": [{"id": m.id, "code": m.code,
            "display_name": m.display_name, "logo": logo(m.code)} for m in methods]}))


async def payment_miniapp_select(request: web.Request) -> web.Response:
    settings: Settings = request.app[SETTINGS_KEY]
    verified = _telegram_init_data(request.headers.get("X-Telegram-Init-Data", ""), settings.telegram_token)
    if not verified:
        return _json({"ok": False, "error": "invalid_init_data"}, 401)
    key = f"{request.remote}:{verified['user_id']}"
    now = time.monotonic()
    bucket = [stamp for stamp in _MINIAPP_REQUESTS.get(key, []) if now - stamp < 60]
    if len(bucket) >= 10:
        return _json({"ok": False, "error": "rate_limited"}, 429)
    bucket.append(now)
    _MINIAPP_REQUESTS[key] = bucket
    try:
        body = await request.json()
        method_id = int(body.get("method_id"))
    except (ValueError, TypeError, json.JSONDecodeError):
        return _json({"ok": False, "error": "invalid_method"}, 400)
    async with make_session_factory(settings)() as session:
        customer = await session.scalar(
            select(CustomerRecord).where(CustomerRecord.telegram_user_id == verified["user_id"])
        )
        order = await session.get(OrderRecord, int(request.match_info["order_id"]))
        method = await session.get(PaymentMethodRecord, method_id)
        if (
            not customer
            or not order
            or order.customer_id != customer.id
            or not method
            or not configured(method)
            or not method.enabled
        ):
            return _json({"ok": False, "error": "order_or_method_unavailable"}, 409)
        if order.payment_status != "pending" or order.order_status != "pending_payment":
            return _json({"ok": False, "error": "order_not_payable"}, 409)
        order.payment_method_id = method.id
        await session.commit()
        return _no_store(_json({"ok": True, "method_id": method.id}))


async def admin_index(request: web.Request) -> web.FileResponse:
    index = (WEB_ROOT / "index.html").read_text(encoding="utf-8")
    # Telegram's Mini App and Cloudflare may retain static assets for hours.
    # Version each asset URL from its content so a deploy cannot leave an old
    # JS/CSS bundle attached to the current HTML shell.
    for asset in ("app.js", "customers.js", "keys.js", "styles.css"):
        digest = hashlib.sha256((WEB_ROOT / asset).read_bytes()).hexdigest()[:12]
        index = index.replace(f'/admin/static/{asset}"', f'/admin/static/{asset}?v={digest}"')
    return web.Response(
        text=index,
        content_type="text/html",
        charset="utf-8",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0", "Pragma": "no-cache"},
    )


async def admin_static_asset(request: web.Request) -> web.Response:
    asset = request.match_info["asset"]
    if asset not in {"app.js", "customers.js", "keys.js", "styles.css"}:
        raise web.HTTPNotFound()
    path = WEB_ROOT / asset
    content_type = "application/javascript" if asset.endswith(".js") else "text/css"
    return web.Response(
        body=path.read_bytes(),
        content_type=content_type,
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0", "Pragma": "no-cache"},
    )


def create_web_app(settings: Settings, bot: Bot, dispatcher: Dispatcher) -> web.Application:
    app = web.Application(
        middlewares=[security_headers_middleware, admin_auth_middleware], client_max_size=2 * 1024 * 1024
    )
    app[SETTINGS_KEY] = settings
    app[BOT_KEY] = bot
    app[DISPATCHER_KEY] = dispatcher
    app[MESSENGER_KEY] = Messenger(make_session_factory(settings), bot)
    app.on_shutdown.append(app[MESSENGER_KEY].close)
    install_key_routes(app, settings, app[MESSENGER_KEY], ADMIN_KEY)
    app.router.add_post("/telegram/webhook", webhook)
    app.router.add_get("/sub/{token}", subscription_feed)
    app.router.add_get("/payment-miniapp/{order_id:[1-9][0-9]{0,18}}", payment_miniapp)
    app.router.add_get("/miniapp/payment/methods/{order_id:[1-9][0-9]{0,18}}", payment_miniapp_methods)
    app.router.add_post("/miniapp/payment/select/{order_id:[1-9][0-9]{0,18}}", payment_miniapp_select)
    app.router.add_get("/miniapp/payment/assets/{asset}", payment_miniapp_asset)
    app.router.add_get("/admin-api/health", health)
    app.router.add_get("/admin-api/summary", summary)
    app.router.add_get("/admin-api/orders", orders)
    app.router.add_get("/admin-api/customers", customers)
    app.router.add_post("/admin-api/messages/{action:preview|send}", message_action)
    app.router.add_get("/admin-api/messages", message_history)
    app.router.add_get("/admin-api/messages/{send_id:[0-9]{1,18}}", message_history)
    app.router.add_get("/admin-api/clients", clients)
    app.router.add_get("/admin-api/actions", actions)
    app.router.add_get("/admin-api/payment-methods", payment_methods)
    app.router.add_post("/admin-api/payment-methods", create_payment_method)
    app.router.add_patch("/admin-api/payment-methods/{method_id}", update_payment_method)
    app.router.add_post("/admin-api/orders/{order_id}/approve", approve_order)
    app.router.add_post("/admin-api/orders/{order_id}/reject", reject_order)
    app.router.add_post("/admin-api/orders/{order_id}/resend", resend_order)
    app.router.add_get("/admin-api/orders/{order_id}/screenshot", payment_screenshot)
    app.router.add_post("/admin-api/clients/{subscription_id}/{action:enable|disable}", set_client_status)
    app.router.add_get("/admin", admin_index)
    app.router.add_get("/admin/", admin_index)
    app.router.add_get("/admin/static/{asset}", admin_static_asset)
    return app
