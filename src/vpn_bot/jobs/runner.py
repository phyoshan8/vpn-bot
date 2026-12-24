from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta

from aiogram import Bot
from sqlalchemy import select

from vpn_bot.config import Settings
from vpn_bot.db.models import CustomerRecord, NodeAccessRecord, SubscriptionRecord
from vpn_bot.db.session import make_session_factory
from vpn_bot.domain.enums import SubscriptionStatus
from vpn_bot.integrations.factory import build_provisioner
from vpn_bot.repositories import VpnBotRepository

logger = logging.getLogger(__name__)


async def run_lifecycle_once(settings: Settings, bot: Bot | None, now: datetime | None = None) -> list[tuple[int, str]]:
    now = now or datetime.utcnow()
    events: list[tuple[int, str]] = []
    session_factory = make_session_factory(settings)
    provisioner = build_provisioner(settings)
    async with session_factory() as session:
        result = await session.execute(
            select(SubscriptionRecord, CustomerRecord)
            .join(CustomerRecord, SubscriptionRecord.customer_id == CustomerRecord.id)
            .where(SubscriptionRecord.status.in_([SubscriptionStatus.ACTIVE.value, SubscriptionStatus.TRIAL.value]))
        )
        for subscription, customer in result.all():
            if subscription.key_sync or subscription.revoked_at:
                continue
            quota_percent = (subscription.used_gb / subscription.quota_gb * 100) if subscription.quota_gb else 0
            event = None
            if subscription.expires_at <= now:
                event = "expired"
            elif subscription.exhausted:
                event = "quota_100"
            elif subscription.expires_at <= now + timedelta(days=1):
                event = "expiry_1d"
            elif subscription.expires_at <= now + timedelta(days=3):
                event = "expiry_3d"
            elif quota_percent >= 80:
                event = "quota_80"
            repo = VpnBotRepository(session)
            if event is None or await repo.notification_was_sent(subscription.id, subscription.cycle, event):
                continue
            if event in {"expired", "quota_100"}:
                nodes = (
                    (
                        await session.execute(
                            select(NodeAccessRecord).where(NodeAccessRecord.subscription_id == subscription.id)
                        )
                    )
                    .scalars()
                    .all()
                )
                try:
                    await provisioner.set_subscription_enabled(
                        [node.remote_client_id for node in nodes if node.remote_client_id], False
                    )
                except Exception as exc:
                    logger.warning(
                        "Provisioner refused hard-limit suspension for subscription %s: %s", subscription.id, exc
                    )
                    continue
                subscription.status = (
                    SubscriptionStatus.EXPIRED.value if event == "expired" else SubscriptionStatus.SUSPENDED.value
                )
                subscription.disable_reason = event
                for node in nodes:
                    node.enabled = False
                await session.commit()
            if bot is not None:
                text = {
                    "expired": "⛔ VPN သက်တမ်းကုန်သွားပါပြီ။ Renew လုပ်ပြီး ပြန်အသုံးပြုနိုင်ပါတယ်။",
                    "quota_100": "⛔ Data quota ပြည့်သွားပါပြီ။ Renew လုပ်ပြီး ပြန်အသုံးပြုနိုင်ပါတယ်။",
                    "expiry_1d": "⏳ VPN သက်တမ်း ၁ ရက်အတွင်းကုန်ပါမယ်။",
                    "expiry_3d": "⏳ VPN သက်တမ်း ၃ ရက်အတွင်းကုန်ပါမယ်။",
                    "quota_80": "⚠️ Data 80% အသုံးပြုပြီးပါပြီ။",
                }[event]
                try:
                    await bot.send_message(customer.telegram_user_id, text)
                except Exception as exc:
                    logger.warning("Lifecycle notification failed for %s: %s", customer.telegram_user_id, exc)
                    continue
            if not await repo.mark_notification_sent(subscription.id, subscription.cycle, event):
                continue
            events.append((subscription.id, event))
    return events


async def lifecycle_worker(settings: Settings, bot: Bot, interval_seconds: int = 300) -> None:
    while True:
        try:
            await run_lifecycle_once(settings, bot)
        except Exception:
            logger.exception("Lifecycle worker failed")
        await asyncio.sleep(interval_seconds)
