from __future__ import annotations

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

from vpn_bot.config import Settings


def validate_telegram_init_data(init_data: str, bot_token: str, max_age_seconds: int = 3600) -> dict | None:
    values = dict(parse_qsl(init_data, keep_blank_values=True))
    supplied_hash = values.pop("hash", "")
    if len(supplied_hash) != 64 or not supplied_hash.isascii() or not bot_token:
        return None
    data_check = "\n".join(f"{key}={values[key]}" for key in sorted(values))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(supplied_hash, expected):
        return None
    try:
        auth_date = int(values.get("auth_date", "0") or 0)
    except ValueError:
        return None
    if auth_date <= 0 or abs(int(time.time()) - auth_date) > max_age_seconds:
        return None
    try:
        user = json.loads(values.get("user", "{}"))
        if isinstance(user, dict) and type(user.get("id")) is int:
            return user
        return None
    except (ValueError, RecursionError):
        return None


def authenticated_admin(authorization: str, settings: Settings) -> int | None:
    if authorization.startswith("tma "):
        user = validate_telegram_init_data(authorization[4:], settings.telegram_token)
        user_id = int(user.get("id", 0)) if user else 0
        return user_id if user_id in settings.admin_ids else None
    if (
        settings.env == "development"
        and settings.admin_dev_token
        and authorization.startswith("Bearer ")
        and hmac.compare_digest(authorization[7:], settings.admin_dev_token)
    ):
        return settings.admin_ids[0] if settings.admin_ids else 0
    return None
