import pytest

from vpn_bot.config import load_settings
from vpn_bot.db.session import init_db, make_session_factory
from vpn_bot.repositories import VpnBotRepository


@pytest.fixture
async def store(tmp_path, monkeypatch):
    monkeypatch.setenv("VPN_BOT_DB_URL", f"sqlite+aiosqlite:///{tmp_path}/store.db")
    monkeypatch.setenv("VPN_BOT_DEFAULT_LOCALE", "en")
    monkeypatch.setenv("VPN_BOT_ENV", "production")
    monkeypatch.setenv("VPN_BOT_PROVISIONER", "mock")
    monkeypatch.setenv("VPN_BOT_DEFAULT_NODE_CODES", "test")
    monkeypatch.setenv("VPN_BOT_ADMIN_IDS", "42")
    settings = load_settings()
    await init_db(settings)
    factory = make_session_factory(settings)
    async with factory() as session:
        repo = VpnBotRepository(session)
        for user in (7, 42):
            await repo.get_or_create_customer(user, "test", default_locale="en")
    return factory
