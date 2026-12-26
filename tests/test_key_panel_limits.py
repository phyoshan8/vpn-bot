from types import SimpleNamespace

from vpn_bot.services.key_panel import expected_limit
from vpn_bot.services.key_views import GB


def test_expected_limit_uses_plan_quota_for_legacy_subscription():
    sub = SimpleNamespace(quota_gb=50, traffic_limit_bytes=None)

    assert expected_limit(sub) == 50 * GB


def test_expected_limit_preserves_explicit_stored_limit():
    sub = SimpleNamespace(quota_gb=50, traffic_limit_bytes=5 * GB)

    assert expected_limit(sub) == 5 * GB
