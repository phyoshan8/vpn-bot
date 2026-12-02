from datetime import datetime, timedelta

from vpn_bot.config import Settings
from vpn_bot.db.models import SubscriptionRecord
from vpn_bot.db.session import init_db, make_engine, make_session_factory
from vpn_bot.jobs.runner import run_lifecycle_once
from vpn_bot.repositories import VpnBotRepository


class RecordingBot:
    def __init__(self, fail: bool = False):
        self.fail = fail
        self.messages = []

    async def send_message(self, user_id, text):
        if self.fail:
            raise RuntimeError("temporary Telegram error")
        self.messages.append((user_id, text))


async def _warning_subscription(settings: Settings, now: datetime) -> int:
    await init_db(settings)
    async with make_session_factory(settings)() as session:
        customer = await VpnBotRepository(session).get_or_create_customer(777, "Lifecycle")
        subscription = SubscriptionRecord(
            customer_id=customer.id,
            plan_code="30d_50gb",
            status="active",
            quota_gb=50,
            duration_days=30,
            used_gb=40,
            expires_at=now + timedelta(days=10),
        )
        session.add(subscription)
        await session.commit()
        await session.refresh(subscription)
        return subscription.id


async def test_lifecycle_warning_is_sent_only_once(tmp_path):
    now = datetime(2026, 1, 1)
    settings = Settings(db_url=f"sqlite+aiosqlite:///{tmp_path}/lifecycle.db", provisioner="mock")
    subscription_id = await _warning_subscription(settings, now)
    bot = RecordingBot()

    first = await run_lifecycle_once(settings, bot, now)
    second = await run_lifecycle_once(settings, bot, now)

    assert first == [(subscription_id, "quota_80")]
    assert second == []
    assert len(bot.messages) == 1
    await make_engine(settings).dispose()


async def test_failed_notification_is_retryable(tmp_path):
    now = datetime(2026, 1, 1)
    settings = Settings(db_url=f"sqlite+aiosqlite:///{tmp_path}/retry.db", provisioner="mock")
    subscription_id = await _warning_subscription(settings, now)

    failed = await run_lifecycle_once(settings, RecordingBot(fail=True), now)
    bot = RecordingBot()
    retried = await run_lifecycle_once(settings, bot, now)

    assert failed == []
    assert retried == [(subscription_id, "quota_80")]
    assert len(bot.messages) == 1
    await make_engine(settings).dispose()
