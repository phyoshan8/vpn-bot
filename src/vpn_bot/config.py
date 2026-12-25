from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv


def _parse_csv_strings(raw: str) -> list[str]:
    values = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        values.append(part)
    return values


def _parse_admin_ids(raw: str) -> list[int]:
    return [int(value) for value in _parse_csv_strings(raw)]


@dataclass(slots=True)
class Settings:
    telegram_token: str = ""
    admin_ids: list[int] = field(default_factory=list)
    db_url: str = "sqlite+aiosqlite:///./vpn_bot.db"
    three_x_ui_base_url: str = ""
    three_x_ui_username: str = ""
    three_x_ui_password: str = ""
    payment_provider: str = "manual"
    env: str = "development"
    default_node_codes: list[str] = field(default_factory=list)
    public_host: str = ""
    default_locale: str = "my"
    brand_name: str = "VPN Store"
    currency: str = "MMK"
    provisioner: str = "mock"
    update_mode: str = "polling"
    listen_host: str = "127.0.0.1"
    listen_port: int = 8787
    public_base_url: str = "http://127.0.0.1:8787"
    subscription_base_url: str = ""
    webhook_secret: str = ""
    admin_dev_token: str = ""
    support_url: str = "https://t.me/example_support"

    @property
    def has_telegram_token(self) -> bool:
        return bool(self.telegram_token)

    @property
    def has_three_x_ui_credentials(self) -> bool:
        return bool(self.three_x_ui_base_url and self.three_x_ui_username and self.three_x_ui_password)


def load_settings(*, load_env_file: bool = False) -> Settings:
    # Local files are development conveniences only. Existing process
    # environment variables always win and production should use a secret store.
    if load_env_file and os.getenv("VPN_BOT_ENV", "development").strip() == "development":
        load_dotenv(Path.cwd() / ".env", override=False)
    return Settings(
        telegram_token=os.getenv("VPN_BOT_TELEGRAM_TOKEN", "").strip(),
        admin_ids=_parse_admin_ids(os.getenv("VPN_BOT_ADMIN_IDS", "")),
        db_url=os.getenv("VPN_BOT_DB_URL", "sqlite+aiosqlite:///./vpn_bot.db").strip(),
        three_x_ui_base_url=os.getenv("VPN_BOT_3XUI_BASE_URL", "").strip(),
        three_x_ui_username=os.getenv("VPN_BOT_3XUI_USERNAME", "").strip(),
        three_x_ui_password=os.getenv("VPN_BOT_3XUI_PASSWORD", "").strip(),
        payment_provider=os.getenv("VPN_BOT_PAYMENT_PROVIDER", "manual").strip() or "manual",
        env=os.getenv("VPN_BOT_ENV", "development").strip() or "development",
        default_node_codes=_parse_csv_strings(os.getenv("VPN_BOT_DEFAULT_NODE_CODES", "")),
        public_host=os.getenv("VPN_BOT_PUBLIC_HOST", "").strip(),
        default_locale=os.getenv("VPN_BOT_DEFAULT_LOCALE", "my").strip() or "my",
        brand_name=os.getenv("VPN_BOT_BRAND_NAME", "VPN Store").strip() or "VPN Store",
        currency=os.getenv("VPN_BOT_CURRENCY", "MMK").strip() or "MMK",
        provisioner=os.getenv("VPN_BOT_PROVISIONER", "mock").strip() or "mock",
        update_mode=os.getenv("VPN_BOT_UPDATE_MODE", "polling").strip() or "polling",
        listen_host=os.getenv("VPN_BOT_LISTEN_HOST", "127.0.0.1").strip() or "127.0.0.1",
        listen_port=int(os.getenv("VPN_BOT_LISTEN_PORT", "8787")),
        public_base_url=os.getenv("VPN_BOT_PUBLIC_BASE_URL", "http://127.0.0.1:8787").strip().rstrip("/"),
        subscription_base_url=os.getenv("VPN_BOT_SUBSCRIPTION_BASE_URL", "").strip().rstrip("/"),
        webhook_secret=os.getenv("VPN_BOT_WEBHOOK_SECRET", "").strip(),
        admin_dev_token=os.getenv("VPN_BOT_ADMIN_DEV_TOKEN", "").strip(),
        support_url=os.getenv("VPN_BOT_SUPPORT_URL", "https://t.me/example_support").strip(),
    )


def public_origin(value: str) -> str | None:
    from urllib.parse import urlsplit

    try:
        url = urlsplit(value)
        if (
            url.scheme != "https"
            or not url.hostname
            or url.username is not None
            or url.query
            or url.fragment
            or url.path not in {"", "/"}
            or any(c.isspace() for c in value)
            or url.port == 0
        ):
            return None
    except ValueError:
        return None
    return f"https://{url.netloc}"


def canonical_subscription_link(link: str | None, subscription_base_url: str, access_token: str | None) -> str | None:
    """Use the configured public host while preserving the existing token."""
    if not link or not subscription_base_url or not access_token:
        return link
    from urllib.parse import urlsplit
    parsed = urlsplit(link)
    if parsed.scheme not in {"http", "https"} or parsed.path.rstrip("/") != f"/sub/{access_token}":
        return link
    return f"{subscription_base_url.rstrip('/')}/sub/{access_token}"
