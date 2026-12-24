from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlalchemy import text

from vpn_bot.db.models import CustomerRecord, OrderRecord, SubscriptionRecord
from vpn_bot.services.customer_segments import SEGMENTS, audience, classify, customer_page, directory, utc

NOW = datetime(2026, 1, 1)
DAY = timedelta(days=1)


def subscription(customer, days, trial=False, status="active", used=0):
    return SubscriptionRecord(
        customer_id=customer,
        plan_code="trial_5gb_3d" if trial else "30d_50gb",
        expires_at=NOW + days * DAY,
        status=status,
        used_gb=used,
        quota_gb=5,
        duration_days=3,
    )


async def test_precedence_utc_expiry_and_multiple_entitlements(store):
    async with store() as session:
        session.add_all(CustomerRecord(id=i, telegram_user_id=i * 100, display_name=f"Name {i}") for i in range(3, 11))
        await session.flush()
        session.add_all(
            [
                subscription(1, 5, True),
                subscription(1, 3),
                subscription(1, 2),
                subscription(1, -2),
                subscription(2, 1, True),
                subscription(2, 0),
                subscription(3, -2, True),
                subscription(3, 0),
                subscription(4, 0, True),
                subscription(6, 9, status="suspended"),
                subscription(7, 2, used=5),
                subscription(8, 5, True),
                subscription(9, 1),
            ]
        )
        (await session.get(CustomerRecord, 10)).trial_used = True
        await session.flush()
        await session.execute(text("UPDATE subscriptions SET expires_at='garbage' WHERE customer_id=8"))
        await session.execute(
            text("UPDATE subscriptions SET expires_at='2026-01-01T06:30:00+06:30' WHERE customer_id=9")
        )
        await session.commit()
        rows = {c["id"]: c async for c in directory(session, now=NOW.replace(tzinfo=UTC))}
        assert [rows[i]["segment"] for i in range(1, 11)] == [
            "paid_active",
            "trial_active",
            "paid_expired",
            "trial_expired",
            "never_started",
            "paid_expired",
            "paid_expired",
            "trial_expired",
            "paid_expired",
            "trial_expired",
        ]
        assert rows[1]["expires_at"] == "2026-01-04T06:30:00+06:30"
        assert rows[1]["expiring_soon"]
        assert not rows[3]["expiring_soon"]
        assert rows[8]["expires_at"] is rows[10]["expires_at"] is utc(None) is None
        later = [c async for c in directory(session, customer_id=1, now=NOW + 3 * DAY)]
        assert later[0]["segment"] == "trial_active"
        page = await customer_page(session, search="", segment="", soon=False, page=1, now=NOW)
        assert page["counts"]["all"] == len(rows)
        for segment in SEGMENTS:
            filtered = await customer_page(session, search="", segment=segment, soon=False, page=1, now=NOW)
            recipients, excluded = await audience(session, segment=segment, now=NOW)
            assert excluded == 0
            assert recipients == filtered["customers"]
            assert len(recipients) == filtered["total"] == page["counts"][segment]
        soon = await customer_page(session, search="", segment="", soon=True, page=1, now=NOW)
        assert soon["total"] == 2


async def test_legacy_trials_and_payment_evidence(store):
    async with store() as session:
        for i in range(3, 7):
            session.add(CustomerRecord(id=i, telegram_user_id=i * 100, display_name="x"))
        await session.flush()
        for i in range(1, 7):
            session.add(
                OrderRecord(
                    customer_id=i,
                    plan_code="trial_5gb_3d" if i <= 3 else "30d_50gb",
                    payment_status="approved" if i != 5 else "rejected",
                    order_status="active",
                    operation="trial" if i <= 3 else "new",
                    provisioning_status="provisioned",
                    created_at=NOW - (3 if i == 2 else 1) * DAY,
                    delivery_status="delivered" if i in {1, 2, 5} else "pending",
                )
            )
        await session.commit()
        assert [c["segment"] async for c in directory(session, now=NOW)] == [
            "paid_expired",
            "never_started",
            "paid_expired",
            "never_started",
            "trial_expired",
            "trial_active",
        ]


async def test_search_and_pages(store):
    async with store() as session:
        c = await session.get(CustomerRecord, 1)
        c.display_name, c.username, c.telegram_user_id = "Lisa", "A_B", 987654
        session.add_all(CustomerRecord(telegram_user_id=i, display_name="Else") for i in range(100, 130))
        await session.commit()
        for q in ("lIsA", "@a_b", "98765", "#1"):
            data = await customer_page(session, search=q, segment="never_started", soon=False, page=1)
            assert [c["id"] for c in data["customers"]] == [1]
            assert data["counts"]["all"] == data["total"] == 1
        assert not [c async for c in directory(session, search="%")]
        data = await customer_page(session, search="", segment="", soon=False, page=2)
        assert data["pages"] == 2 and data["total"] == 32
        assert [c["id"] for c in data["customers"]] == [7, 6, 5, 4, 3, 2, 1]


def test_null_expiry_never_grants_active_access():
    row = SimpleNamespace(
        trial_used=False, code="30d_50gb", is_trial=False, kind=None, status="active", has_quota=True, end_date=None
    )
    assert classify([row], NOW) == ("paid_expired", None)


async def test_linked_renewal_uses_extended_subscription_expiry_once(store):
    async with store() as session:
        sub = subscription(1, -1)
        session.add(sub)
        await session.flush()
        session.add(
            OrderRecord(
                customer_id=1,
                subscription_id=sub.id,
                plan_code=sub.plan_code,
                payment_status="approved",
                order_status="active",
                operation="renew",
                provisioning_status="provisioned",
                delivery_status="delivered",
            )
        )
        sub.expires_at = NOW + 29 * DAY
        sub.cycle += 1
        await session.commit()
        rows, excluded = await audience(session, segment="paid_active", now=NOW)
        assert excluded == 0 and len(rows) == 1
        assert utc(rows[0]["expires_at"]) == sub.expires_at
