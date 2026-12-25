from vpn_bot.config import canonical_subscription_link, load_settings


def test_canonical_subscription_link_rehosts_only_matching_http_sub_link():
    assert canonical_subscription_link(
        "https://admin.example.test/sub/keep-me", "https://vpn.example.test", "keep-me"
    ) == "https://vpn.example.test/sub/keep-me"
    assert canonical_subscription_link(
        "vless://node/sub/keep-me", "https://vpn.example.test", "keep-me"
    ) == "vless://node/sub/keep-me"
    assert canonical_subscription_link(
        "https://admin.example.test/sub/other", "https://vpn.example.test", "keep-me"
    ) == "https://admin.example.test/sub/other"


def test_default_settings_parse_without_env(monkeypatch):
    monkeypatch.delenv("VPN_BOT_TELEGRAM_TOKEN", raising=False)
    monkeypatch.delenv("VPN_BOT_ADMIN_IDS", raising=False)
    monkeypatch.delenv("VPN_BOT_DEFAULT_NODE_CODES", raising=False)
    monkeypatch.delenv("VPN_BOT_PUBLIC_HOST", raising=False)
    settings = load_settings()
    assert settings.telegram_token == ""
    assert settings.admin_ids == []
    assert settings.payment_provider == "manual"
    assert settings.default_node_codes == []
    assert settings.public_host == ""


def test_default_node_codes_parse_from_env(monkeypatch):
    monkeypatch.setenv("VPN_BOT_DEFAULT_NODE_CODES", "sg-1, jp-1")

    settings = load_settings()

    assert settings.default_node_codes == ["sg-1", "jp-1"]


def test_public_host_parse_from_env(monkeypatch):
    monkeypatch.setenv("VPN_BOT_PUBLIC_HOST", "198.51.100.10")

    settings = load_settings()

    assert settings.public_host == "198.51.100.10"


def test_subscription_base_url_is_separate_from_admin_origin(monkeypatch):
    monkeypatch.setenv("VPN_BOT_PUBLIC_BASE_URL", "https://admin-api.example.test")
    monkeypatch.setenv("VPN_BOT_SUBSCRIPTION_BASE_URL", "https://vpn.example.test")
    settings = load_settings()
    assert settings.public_base_url == "https://admin-api.example.test"
    assert settings.subscription_base_url == "https://vpn.example.test"
