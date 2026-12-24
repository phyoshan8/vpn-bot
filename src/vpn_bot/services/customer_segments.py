"""One read-only entitlement projection for the directory and message audiences."""

from collections import Counter
from datetime import UTC, datetime, timedelta

from sqlalchemy import String, and_, cast, literal, or_, select, union_all

from vpn_bot.bot.display import trial, yangon
from vpn_bot.db.models import CustomerRecord as Customer
from vpn_bot.db.models import MessageExclusion, PlanRecord
from vpn_bot.db.models import OrderRecord as Order
from vpn_bot.db.models import SubscriptionRecord as Sub
from vpn_bot.domain.models import ALL_KNOWN_PLANS

SEGMENTS = ("paid_active", "trial_active", "paid_expired", "trial_expired", "never_started")
SOON = timedelta(days=3)
DURATIONS = {plan.code: plan.duration_days for plan in ALL_KNOWN_PLANS}
PAGE_SIZE = 25


def utc(value):
    """The app stores naive UTC. Read legacy dates as strings to tolerate malformed SQLite values."""
    if value is None:
        return None
    try:
        dt = datetime.fromisoformat(value) if isinstance(value, str) else value
        dt = dt.astimezone(UTC).replace(tzinfo=None) if dt.tzinfo else dt
        # Leave room for the display timezone on out-of-range legacy values.
        return dt if dt < datetime.max - timedelta(days=1) else None
    except (ValueError, OverflowError):
        return None


def classify(rows, now):
    # Keep the furthest expiry in each class, independent of insert order or renewals in place.
    evidence = {"trial_expired": None} if rows[0].trial_used else {}
    for row in rows:
        if row.kind is None and row.status in {None, "pending", "failed"}:
            continue
        # A manual plan is paid unless its catalogue entry explicitly marks a trial.
        free = row.is_trial or (
            getattr(row, "source", None) != "manual"
            and (row.kind == "trial" or row.status == "trial" or trial(row.code or ""))
        )
        expiry = utc(row.end_date)
        active = row.status in {"active", "trial"} and row.has_quota
        if row.kind is not None:
            # Only orphan orders reach here. Trial reservations are approved before delivery.
            if free and not row.delivered:
                continue
            active = False
            start = utc(row.start_date)
            days = row.duration_days or DURATIONS.get(row.code)
            if free and start and days and 0 < days < (datetime.max - start).days:
                expiry = start + timedelta(days=days)
                active = row.status not in {"expired", "suspended"} and start <= now
        prefix = "trial" if free else "paid"
        key = prefix + ("_active" if active and expiry and expiry > now else "_expired")
        if key not in evidence or (expiry and (not evidence[key] or expiry > evidence[key])):
            evidence[key] = expiry
    segment = next((name for name in SEGMENTS if name in evidence), "never_started")
    return segment, evidence.get(segment)


def projection(customer_id, search):
    # One snapshot, no joins multiplying order and subscription histories. A linked renewal
    # uses the subscription's actual extended expiry, never another inferred plan duration.
    subs = select(
        Sub.customer_id,
        Sub.plan_code.label("code"),
        Sub.status,
        and_(Sub.revoked_at.is_(None), ~Sub.exhausted).label("has_quota"),
        cast(Sub.expires_at, String).label("end_date"),
        literal(None).label("kind"),
        literal(None).label("start_date"),
        literal(False).label("delivered"),
        Sub.source,
    )
    orphan = (
        select(
            Order.customer_id,
            Order.plan_code,
            Order.order_status,
            literal(False),
            literal(None),
            Order.operation,
            cast(Order.created_at, String),
            Order.delivery_status == "delivered",
            literal(None),
        )
        .outerjoin(Sub, and_(Sub.id == Order.subscription_id, Sub.customer_id == Order.customer_id))
        .where(
            Sub.id.is_(None),
            Order.order_status.notin_(["rejected", "cancelled"]),
            Order.payment_status != "rejected",
            or_(Order.payment_status == "approved", Order.delivery_status == "delivered"),
        )
    )
    if customer_id is not None:
        subs = subs.where(Sub.customer_id == customer_id)
        orphan = orphan.where(Order.customer_id == customer_id)
    history = union_all(subs, orphan).subquery()
    query = (
        select(
            Customer.id,
            Customer.display_name,
            Customer.username,
            Customer.telegram_user_id,
            Customer.locale,
            Customer.trial_used,
            MessageExclusion.reason,
            history,
            PlanRecord.is_trial,
            PlanRecord.duration_days,
        )
        .outerjoin(history, history.c.customer_id == Customer.id)
        .outerjoin(PlanRecord, PlanRecord.code == history.c.code)
        .outerjoin(MessageExclusion, MessageExclusion.customer_id == Customer.id)
        .order_by(Customer.id.desc())
    )
    if customer_id is not None:
        query = query.where(Customer.id == customer_id)
    if search:
        query = query.where(
            or_(
                Customer.display_name.icontains(search, autoescape=True),
                Customer.username.icontains(search.removeprefix("@"), autoescape=True),
                cast(Customer.telegram_user_id, String).contains(search, autoescape=True),
                cast(Customer.id, String) == search.removeprefix("#"),
            )
        )
    return query


async def directory(session, *, now=None, search="", customer_id=None):
    now = utc(now) if now else datetime.utcnow()
    result = await session.stream(projection(customer_id, search).execution_options(yield_per=500))
    group: list = []
    async for row in result:
        if group and group[0].id != row.id:
            yield customer_view(group, now)
            group = []
        group.append(row)
    if group:
        yield customer_view(group, now)


def customer_view(rows, now):
    customer = rows[0]
    segment, expiry = classify(rows, now)
    return {
        "id": customer.id,
        "display_name": customer.display_name,
        "username": customer.username,
        "telegram_user_id": customer.telegram_user_id,
        "trial_used": customer.trial_used,
        "locale": customer.locale,
        "segment": segment,
        "has_manual": any(row.source == "manual" for row in rows),
        "expires_at": yangon(expiry).isoformat() if expiry else None,
        "expiring_soon": segment.endswith("_active") and expiry - now <= SOON,
        "excluded": customer.reason or ("unreachable" if customer.telegram_user_id <= 0 else None),
    }


async def customer_page(session, *, search, segment, soon, page, now=None):
    counts = Counter(dict.fromkeys(SEGMENTS, 0))
    customers = []
    total = 0
    async for customer in directory(session, now=now, search=search):
        if soon and not customer["expiring_soon"]:
            continue
        counts[customer["segment"]] += 1
        if segment and customer["segment"] != segment:
            continue
        if (page - 1) * PAGE_SIZE <= total < page * PAGE_SIZE:
            customers.append(customer)
        total += 1
    return dict(
        ok=True,
        counts={"all": sum(counts.values()), **counts},
        customers=customers,
        page=page,
        total=total,
        pages=(total + PAGE_SIZE - 1) // PAGE_SIZE,
    )


async def audience(session, *, customer_id=None, segment=None, now=None):
    if (customer_id is None) == (segment is None) or (segment is not None and segment not in SEGMENTS):
        raise ValueError("Select one customer or a named segment")
    recipients = []
    excluded = 0
    async for customer in directory(session, customer_id=customer_id, now=now):
        if segment and customer["segment"] != segment:
            continue
        if customer["excluded"]:
            excluded += 1
        else:
            recipients.append(customer)
    return recipients, excluded
