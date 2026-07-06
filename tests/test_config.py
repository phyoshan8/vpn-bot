from vpn_bot.config import load_settings


def test_default_settings_parse_without_env(monkeypatch):
    monkeypatch.delenv("VPN_BOT_TELEGRAM_TOKEN", raising=False)
    monkeypatch.delenv("VPN_BOT_ADMIN_IDS", raising=False)
    settings = load_settings()
    assert settings.telegram_token == ""
    assert settings.admin_ids == []
    assert settings.payment_provider == "manual"
