"""Customer-facing names for current and migrated records."""

import re
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from vpn_bot.bot.i18n import tr
from vpn_bot.domain.order_lifecycle import OrderLifecycle, order_view


def trial(code):
    return code.lower().startswith("trial") or code.lower().startswith("free_trial")


def plan_name(code, locale, sub=None, *, free=False):
    code = code.lower()
    free = free or trial(code) or getattr(sub, "status", None) == "trial"
    title = tr(locale, "အခမဲ့စမ်းသပ်ခွင့်", "Free trial") if free else tr(locale, "ပရီမီယံ", "Premium")
    days = re.search(r"(\d+)d", code)
    gb = re.search(r"(\d+)gb", code)
    duration = int(days[1]) if days else getattr(sub, "duration_days", None)
    quota = int(gb[1]) if gb else getattr(sub, "quota_gb", None)
    if not free and not (code.startswith("premium") or (days and gb)):
        title = tr(locale, "VPN အစီအစဉ်", "VPN plan")
    if duration and quota:
        return title + tr(locale, f" · {duration} ရက် · {quota} GB", f" · {duration} days · {quota} GB")
    return title


def expired(sub):
    return sub is not None and (sub.status == "expired" or sub.expires_at <= datetime.utcnow())


def stale_preparing(order, now=None):
    now = now or datetime.utcnow()
    return bool(
        order
        and order.provisioning_status not in {"provisioned", "failed"}
        and order.delivery_status != "delivered"
        and order.created_at <= now - timedelta(hours=24)
    )


def yangon(dt):
    return dt.replace(tzinfo=UTC).astimezone(ZoneInfo("Asia/Yangon"))


def access_link(sub):
    if sub and sub.status in {"trial", "active"} and not expired(sub) and not getattr(sub, "exhausted", False):
        from vpn_bot.config import canonical_subscription_link, load_settings
        link = canonical_subscription_link(
            sub.subscription_link, load_settings().subscription_base_url, getattr(sub, "access_token", None)
        )
        if link != sub.subscription_link:
            sub.subscription_link = link
        return link
    return None


def expiry_text(sub, locale):
    date = f"{yangon(sub.expires_at):%Y-%m-%d %H:%M} Asia/Yangon"
    if expired(sub):
        if sub.expires_at > datetime.utcnow():
            return ""
        return tr(locale, "သက်တမ်းကုန်ရက်", "Expired on") + " · " + date
    minutes = max(1, int((sub.expires_at - datetime.utcnow()).total_seconds() // 60))
    days, hours = divmod(minutes // 60, 24)
    remaining = tr(locale, f"{days} ရက် {hours} နာရီ ကျန်", f"{days}d {hours}h left")
    if minutes < 60:
        remaining = tr(locale, f"{minutes} မိနစ် ကျန်", f"{minutes} min left")
    return tr(locale, "သက်တမ်းကုန်မည့်ရက်", "Expires") + " · " + date + " · " + remaining


def status(sub, locale, order=None):
    if order and (order.order_status == "rejected" or order.payment_status == "rejected"):
        return tr(locale, "ငွေပေးချေမှု ငြင်းပယ်ထားသည်", "Payment rejected")
    if order and order.order_status == "expired":
        return tr(locale, "သက်တမ်းကုန်ပြီ", "Expired")
    if expired(sub) and (not order or (order.order_status == "rejected" and sub and trial(sub.plan_code))):
        return tr(locale, "သက်တမ်းကုန်ပြီ", "Expired")
    if stale_preparing(order):
        return tr(locale, "ဖွင့်မရသေးပါ။ အကူအညီတောင်းပါ။", "Setup stalled · Contact support")
    if expired(sub):
        return tr(locale, "သက်တမ်းကုန်ပြီ", "Expired")
    if order:
        if order.order_status == "cancelled":
            return tr(locale, "ပယ်ဖျက်ပြီး", "Cancelled")
        if order.payment_status == "under_review" or order.order_status == "payment_review":
            return tr(locale, "ငွေပေးချေမှု စစ်ဆေးနေသည်", "Payment under review")
        if order.payment_status in {"pending", "awaiting_payment"}:
            return tr(locale, "ငွေပေးချေရန် စောင့်နေသည်", "Awaiting payment")
        if order.provisioning_status == "failed" or order.order_status == "failed":
            return tr(locale, "ဖွင့်မရသေးပါ။ အကူအညီတောင်းပါ။", "Setup failed · Contact support")
        if order.provisioning_status != "provisioned":
            return tr(locale, "ချိတ်ဆက်ရန် ပြင်ဆင်နေသည်", "Setting up access")
        if order.delivery_status == "failed":
            return tr(locale, "လင့်ခ်ပို့မရပါ။ ထပ်ကြိုးစားပါ။", "Delivery failed · Retry from Account")
        if order.delivery_status == "pending":
            return tr(locale, "လင့်ခ်ပို့ရန် စောင့်နေသည်", "Waiting for delivery")
    if sub and sub.status == "revoked":
        return tr(locale, "ပိတ်သိမ်းထားသည်", "Revoked")
    if sub and (sub.status == "suspended" or getattr(sub, "exhausted", False)):
        return tr(locale, "ယာယီရပ်ထားသည်", "Suspended")
    if sub and sub.status in {"active", "trial"}:
        return tr(locale, "အသုံးပြုနိုင်သည်", "Active")
    if order and order.delivery_status == "delivered":
        return tr(locale, "ပို့ပြီး", "Delivered")
    return tr(locale, "အကူအညီတောင်းပါ", "Contact support")


def order_text(order, sub, locale):
    free = order.operation == "trial" or trial(order.plan_code) or (sub and trial(sub.plan_code))
    code = sub.plan_code if sub and trial(sub.plan_code) else order.plan_code
    name = plan_name(code, locale, sub, free=free)
    lines = [
        f"#{order.id} · {yangon(order.created_at):%Y-%m-%d %H:%M} Asia/Yangon · {name}",
        order_view(order, locale, sub).label,
    ]
    if (
        sub
        and order_view(order, subscription=sub).lifecycle is not OrderLifecycle.REJECTED
        and (expired(sub) or order.provisioning_status == "provisioned")
    ):
        lines.append(expiry_text(sub, locale))
    return "\n".join(filter(None, lines))
