import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

from vpn_bot.config import Settings
from vpn_bot.web.auth import authenticated_admin, validate_telegram_init_data


def _signed_init_data(token: str, user_id: int, auth_date: int) -> str:
    values = {
        "auth_date": str(auth_date),
        "query_id": "test-query",
        "user": json.dumps({"id": user_id}, separators=(",", ":")),
    }
    data_check = "\n".join(f"{key}={values[key]}" for key in sorted(values))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    values["hash"] = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


def test_telegram_init_data_accepts_valid_admin():
    token = "123456:test-token"
    now = int(time.time())
    init_data = _signed_init_data(token, 42, now)
    settings = Settings(telegram_token=token, admin_ids=[42], env="production")

    assert validate_telegram_init_data(init_data, token) == {"id": 42}
    assert authenticated_admin(f"tma {init_data}", settings) == 42


def test_telegram_init_data_rejects_tampering_and_expiry():
    token = "123456:test-token"
    now = int(time.time())
    valid = _signed_init_data(token, 42, now)
    expired = _signed_init_data(token, 42, now - 7200)

    assert validate_telegram_init_data(valid.replace("test-query", "changed"), token) is None
    assert validate_telegram_init_data(expired, token) is None


def test_development_token_is_disabled_in_production():
    development = Settings(admin_ids=[42], env="development", admin_dev_token="local-only")
    production = Settings(admin_ids=[42], env="production", admin_dev_token="local-only")

    assert authenticated_admin("Bearer local-only", development) == 42
    assert authenticated_admin("Bearer local-only", production) is None
