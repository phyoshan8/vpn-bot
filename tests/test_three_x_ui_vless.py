from urllib.parse import parse_qs, urlparse

from vpn_bot.config import Settings
from vpn_bot.integrations.three_x_ui.client import ThreeXUIClient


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
