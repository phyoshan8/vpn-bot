from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup

from vpn_bot.bot.i18n import label
from vpn_bot.config import public_origin
from vpn_bot.services.payments import available

ADMIN_DASHBOARD_BASE_URL = "https://admin-api.pyaephyoshan.it.com"


def admin_dashboard_url(base_url: str | None = None) -> str:
    import hashlib
    from pathlib import Path

    static_root = Path(__file__).resolve().parents[1] / "web" / "static"
    digest = hashlib.sha256((static_root / "app.js").read_bytes()).hexdigest()[:12]
    origin = public_origin(base_url) if base_url is not None else ADMIN_DASHBOARD_BASE_URL
    return f"{origin}/admin?v={digest}"


def main_menu(locale: str = "my", admin: bool = False) -> ReplyKeyboardMarkup:
    rows = [
        [KeyboardButton(text=label("orders", locale))],
        [KeyboardButton(text=label("plans", locale)), KeyboardButton(text=label("account", locale))],
        [KeyboardButton(text=label("usage", locale)), KeyboardButton(text=label("resend", locale))],
        [KeyboardButton(text=label("renew", locale)), KeyboardButton(text=label("setup", locale))],
        [KeyboardButton(text=label("support", locale)), KeyboardButton(text=label("language", locale))],
    ]
    if admin:
        rows.append([KeyboardButton(text="🛠 Admin")])
    return ReplyKeyboardMarkup(
        keyboard=rows,
        resize_keyboard=True,
    )


def admin_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Pending Payments"), KeyboardButton(text="Search Customer")],
            [KeyboardButton(text="Retry Provisioning"), KeyboardButton(text="Resend Access")],
        ],
        resize_keyboard=True,
    )


def language_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🇲🇲 မြန်မာ", callback_data="language:my"),
                InlineKeyboardButton(text="🇬🇧 English", callback_data="language:en"),
            ]
        ]
    )


def plan_label(plan, locale: str) -> str:
    name = plan.name_my if locale == "my" else plan.name_en
    price = "Free" if plan.price_minor == 0 else f"{plan.price_minor:,} {plan.currency}"
    return f"{name} — {price}"


def plans_keyboard(plans: list[object], locale: str) -> InlineKeyboardMarkup:
    rows = []
    for plan in plans:
        rows.append([InlineKeyboardButton(text=plan_label(plan, locale), callback_data=f"plan:{plan.code}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def payment_methods_keyboard(order_id: int, methods: list[object]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=payment_method_button_label(method), callback_data=f"payment:{order_id}:{method.id}"
                )
            ]
            for method in methods
            if available(method)
        ]
    )


# Telegram inline buttons are text-only. These neutral Unicode markers provide
# quick visual differentiation without pretending to be official brand artwork.
# Keep the configured display name as the source of truth and leave unknown
# methods untouched. Official logo assets can be added later if supplied and
# licensed by the operator; callbacks deliberately remain unchanged.
PAYMENT_METHOD_MARKERS = {
    "kbz": "🔵",
    "kbzpay": "🔵",
    "wave": "🟣",
    "wavemoney": "🟣",
    "aya": "🟠",
    "ayapay": "🟠",
}


def payment_method_button_label(method: object) -> str:
    display_name = str(getattr(method, "display_name", "")).strip()
    code = str(getattr(method, "code", "")).casefold().replace("_", "").replace("-", "").replace(" ", "")
    marker = PAYMENT_METHOD_MARKERS.get(code)
    if not marker or display_name.startswith(marker):
        return display_name
    return f"{marker} {display_name}"


def support_keyboard(locale: str, support_url: str) -> InlineKeyboardMarkup:
    issues = [
        ("link", "🔗 Link မအလုပ်လုပ်ပါ" if locale == "my" else "🔗 Link not working"),
        ("setup", "📱 Setup မသိပါ" if locale == "my" else "📱 Setup help"),
        ("payment", "💳 Payment စစ်ပေးပါ" if locale == "my" else "💳 Check payment"),
        ("lost", "🔎 Link ပျောက်သွားပါပြီ" if locale == "my" else "🔎 Lost link"),
        ("renew", "🔄 Renew လုပ်ချင်ပါတယ်" if locale == "my" else "🔄 Renew"),
        ("refund", "↩️ Refund တောင်းချင်ပါတယ်" if locale == "my" else "↩️ Refund request"),
    ]
    rows = [[InlineKeyboardButton(text=text, callback_data=f"support:{code}")] for code, text in issues]
    rows.append([InlineKeyboardButton(text="💬 Contact Admin", url=support_url)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def dashboard_keyboard(base_url):
    from aiogram.types import WebAppInfo

    url = public_origin(base_url)
    if not url:
        return None
    button = InlineKeyboardButton(
        text="🔵 Admin Dashboard", style="primary", web_app=WebAppInfo(url=admin_dashboard_url(base_url))
    )
    return InlineKeyboardMarkup(inline_keyboard=[[button]])


def payment_controls(order_id, locale, number=None):
    from aiogram.types import CopyTextButton

    from vpn_bot.bot.i18n import tr

    rows = []
    if number:
        rows.append(
            [
                InlineKeyboardButton(
                    text=tr(locale, "အကောင့်နံပါတ်ကူးရန်", "Copy account number"), copy_text=CopyTextButton(text=number)
                )
            ]
        )
        rows.append(
            [
                InlineKeyboardButton(
                    text=tr(locale, "ငွေပေးချေနည်းပြောင်းရန်", "Change payment method"),
                    callback_data=f"pay:change:{order_id}",
                )
            ]
        )
    rows.append(
        [
            InlineKeyboardButton(text=tr(locale, "နောက်သို့", "Back"), callback_data=f"pay:back:{order_id}"),
            InlineKeyboardButton(text=tr(locale, "ပယ်ဖျက်ရန်", "Cancel"), callback_data=f"pay:cancel:{order_id}"),
        ]
    )
    return rows


def customer_actions(locale, *, history=False, pagination=None, link=None, renew=False):
    from aiogram.types import CopyTextButton

    from vpn_bot.bot.i18n import tr

    def action(text, data):
        return InlineKeyboardButton(text=text, callback_data=data)

    rows = [pagination] if pagination else []
    if link and len(link) <= 256:
        rows.append(
            [
                InlineKeyboardButton(
                    text=tr(locale, "🔗 လင့်ခ်ကူးရန်", "🔗 Copy key / link"), copy_text=CopyTextButton(text=link)
                )
            ]
        )
    purchase = [action(tr(locale, "🛒 ဝယ်ရန်", "🛒 Buy"), "menu:plans")]
    if renew:
        purchase.append(action(label("renew", locale), "menu:renew"))
    rows.append(purchase)
    rows.append(
        [
            action(label("account", locale), "account") if history else action(label("orders", locale), "my_orders"),
            action(label("support", locale), "menu:support"),
        ]
    )
    rows.append([action(tr(locale, "↩️ နောက်သို့", "↩️ Back"), "menu:back")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
