import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

from vpn_bot.web.server import _telegram_init_data


def signed(user_id=7, auth_date=None, token="123:abc"):
    auth_date = auth_date or int(time.time())
    values = {"auth_date": str(auth_date), "user": json.dumps({"id": user_id}, separators=(",", ":"))}
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    check = "\n".join(f"{k}={values[k]}" for k in sorted(values))
    values["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(values)


def test_telegram_init_data_hmac_and_expiry():
    assert _telegram_init_data(signed(), "123:abc")["user_id"] == 7
    assert _telegram_init_data(signed(auth_date=int(time.time()) - 301), "123:abc") is None
    assert _telegram_init_data(signed().replace("id%22%3A7", "id%22%3A8"), "123:abc") is None
