from types import SimpleNamespace

from vpn_bot.bot.handlers.admin import _is_admin_message
from vpn_bot.config import Settings


def _message_from(user_id: int):
    return SimpleNamespace(from_user=SimpleNamespace(id=user_id))


def test_admin_message_allows_configured_admin_id():
    settings = Settings(admin_ids=[123])

    assert _is_admin_message(_message_from(123), settings) is True


def test_admin_message_rejects_unknown_user():
    settings = Settings(admin_ids=[123])

    assert _is_admin_message(_message_from(999), settings) is False


def test_admin_message_rejects_when_no_user_is_available():
    settings = Settings(admin_ids=[123])
    message = SimpleNamespace(from_user=None)

    assert _is_admin_message(message, settings) is False
