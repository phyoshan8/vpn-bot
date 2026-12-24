from urllib.parse import parse_qs, urlparse

from vpn_bot.config import Settings
from vpn_bot.integrations.three_x_ui.client import ThreeXUIClient


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class FakeHttpClient:
    def __init__(self, payload):
        self.payload = payload
        self.cookies = {"session": "redacted-test-cookie"}

    async def post(self, *args, **kwargs):
        return FakeResponse(self.payload)

    async def get(self, *args, **kwargs):
        return FakeResponse({"success": True})


async def test_login_rejects_panel_auth_failure_without_accepting_session():
    client = ThreeXUIClient(Settings(three_x_ui_base_url="https://panel.example.test"))
    client._client = FakeHttpClient({"success": False})

    async def no_csrf():
        return None

    client._get_csrf_token = no_csrf
    try:
        await client._login()
    except ValueError as exc:
        assert str(exc) == "3x-ui authentication failed"
    else:
        raise AssertionError("failed panel login was accepted")


def test_vless_reality_url_matches_client_compatible_shape():
    settings = Settings(
        three_x_ui_base_url="https://panel.example.test",
        public_host="vpn.example.test",
    )
    client = ThreeXUIClient(settings)
    inbound = {
        "port": 45819,
        "streamSettings": {
            "network": "tcp",
            "realitySettings": {
                "serverNames": ["www.example.com"],
                "shortIds": ["18"],
                "settings": {
                    "publicKey": "public-key",
                    "fingerprint": "chrome",
                },
            },
        },
    }

    link = client._build_vless_url(inbound, "client-uuid", "sg-1")
    parsed = urlparse(link)
    query = parse_qs(parsed.query, keep_blank_values=True)

    assert link.startswith("vless://client-uuid@vpn.example.test:45819/?")
    assert parsed.fragment == "sg-1"
    assert query == {
        "type": ["tcp"],
        "encryption": ["none"],
        "flow": [""],
        "security": ["reality"],
        "pbk": ["public-key"],
        "fp": ["chrome"],
        "sni": ["www.example.com"],
        "sid": ["18"],
        "headerType": ["none"],
    }
