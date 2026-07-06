from __future__ import annotations

from dataclasses import dataclass
import os
from typing import List


def _parse_admin_ids(raw: str) -> List[int]:
    values = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        values.append(int(part))
    return values


@dataclass(slots=True)
class Settings:
    telegram_token: str = ""
    admin_ids: List[int] = None
    db_url: str = "sqlite+aiosqlite:///./vpn_bot.db"
    three_x_ui_base_url: str = ""
    three_x_ui_username: str = ""
    three_x_ui_password: str = ""
    payment_provider: str = "manual"
    env: str = "development"

    @property
    def has_telegram_token(self) -> bool:
        return bool(self.telegram_token)

    @property
    def has_three_x_ui_credentials(self) -> bool:
        return bool(self.three_x_ui_base_url and self.three_x_ui_username and self.three_x_ui_password)


def load_settings() -> Settings:
    return Settings(
        telegram_token=os.getenv("VPN_BOT_TELEGRAM_TOKEN", "").strip(),
        admin_ids=_parse_admin_ids(os.getenv("VPN_BOT_ADMIN_IDS", "")),
        db_url=os.getenv("VPN_BOT_DB_URL", "sqlite+aiosqlite:///./vpn_bot.db").strip(),
        three_x_ui_base_url=os.getenv("VPN_BOT_3XUI_BASE_URL", "").strip(),
        three_x_ui_username=os.getenv("VPN_BOT_3XUI_USERNAME", "").strip(),
        three_x_ui_password=os.getenv("VPN_BOT_3XUI_PASSWORD", "").strip(),
        payment_provider=os.getenv("VPN_BOT_PAYMENT_PROVIDER", "manual").strip() or "manual",
        env=os.getenv("VPN_BOT_ENV", "development").strip() or "development",
    )
