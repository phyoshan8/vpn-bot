"""Preview-bound sends for the single webhook process. Never retry an uncertain Telegram delivery."""

import asyncio
import hashlib
import logging
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from time import monotonic
from uuid import uuid4

from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter
from sqlalchemy import func, select, update

from vpn_bot.bot.display import yangon
from vpn_bot.db.models import AdminActionRecord, AdminMessage, CustomerRecord, MessageExclusion, MessageReceipt
from vpn_bot.db.session import write
from vpn_bot.services.customer_segments import SEGMENTS, audience


class MessageError(Exception):
    def __init__(self, message, status=400):
        self.message = message
        self.status = status


def validate_draft(payload):
    text = payload.get("body")
    if (
        not isinstance(text, str)
        or not text.strip()
        or len(text) > 4096
        or any(ord(c) < 32 and c not in "\n\t" or 0xD800 <= ord(c) <= 0xDFFF for c in text)
    ):
        raise MessageError("Enter 1–4096 characters of plain text.")
    customer = payload.get("customer_id")
    if set(payload) == {"body", "customer_id"} and type(customer) is int and 0 < customer < 2**63:
        return {"customer_id": customer}
    if set(payload) == {"body", "segment"} and payload["segment"] in SEGMENTS:
        return {"segment": payload["segment"]}
    raise MessageError("Choose one customer or a named segment.")


def fingerprint(recipients):
    digest = hashlib.sha256()
    for row in recipients:
        digest.update(f"{row['id']}:{row['telegram_user_id']};".encode())
    return digest.digest()


@dataclass(frozen=True)
class Preview:
    admin: int
    expires: float
    target: dict
    body: str
    count: int
    excluded: int
    fingerprint: bytes


class Messenger:
    def __init__(self, factory, bot):
        self.factory = factory
        self.bot = bot
        self.previews = {}
        self.tasks = set()
        self.delivery_lock = asyncio.Lock()
        self.cooldown = 0.0

    async def preview(self, admin, payload):
        target = validate_draft(payload)
        async with self.factory() as session:
            rows, excluded = await audience(session, **target)
        if not rows and not excluded and "customer_id" in target:
            raise MessageError("Customer not found.", 404)
        now = monotonic()
        self.previews = {key: p for key, p in self.previews.items() if p.expires > now}
        if len(self.previews) >= 256:
            self.previews.pop(next(iter(self.previews)))
        key = str(uuid4())
        self.previews[key] = Preview(admin, now + 300, target, payload["body"], len(rows), excluded, fingerprint(rows))
        return dict(
            ok=True,
            **target,
            body=payload["body"],
            idempotency_key=key,
            count=len(rows),
            excluded=excluded,
            sample=rows[:3],
        )

    async def submit(self, admin, payload):
        key = payload.get("idempotency_key")
        if (
            set(payload) != {"idempotency_key", "confirmed"}
            or payload.get("confirmed") is not True
            or not isinstance(key, str)
            or len(key) != 36
            or not key.isascii()
        ):
            raise MessageError("Preview and explicit confirmation required.")

        async def claim(session):
            previous = await session.scalar(select(AdminMessage).where(AdminMessage.idempotency_key == key))
            if previous and previous.admin_id == admin:
                return previous, []
            preview = self.previews.get(key)
            if not preview or preview.admin != admin or preview.expires <= monotonic() or not preview.count:
                raise MessageError("Preview expired or empty. Preview again.", 409)
            recent = await session.scalar(
                select(func.count())
                .select_from(AdminMessage)
                .where(
                    AdminMessage.admin_id == admin, AdminMessage.created_at > datetime.utcnow() - timedelta(minutes=1)
                )
            )
            if recent >= 5:
                raise MessageError("Five sends per minute allowed. Try again shortly.", 429)
            rows, excluded = await audience(session, **preview.target)
            changed = fingerprint(rows) != preview.fingerprint or excluded != preview.excluded
            kind = "segment" if "segment" in preview.target else "customer"
            send = AdminMessage(
                admin_id=admin,
                idempotency_key=key,
                target_type=kind,
                target=str(next(iter(preview.target.values()))),
                body=preview.body,
                previewed=preview.count,
                resolved=len(rows),
                excluded=excluded,
                status="changed" if changed else "sending",
            )
            session.add(send)
            await session.flush()
            session.add(
                AdminActionRecord(
                    admin_telegram_user_id=admin,
                    action_type="message",
                    target_ref=f"message:{send.id} · {kind}:{send.target}",
                )
            )
            if changed:
                return send, []
            session.add_all(MessageReceipt(send_id=send.id, customer_id=row["id"], status="queued") for row in rows)
            return send, rows

        send, recipients = await write(self.factory, claim)
        self.previews.pop(key, None)
        if send.status == "changed":
            raise MessageError("Audience changed. Preview again.", 409)
        if recipients:
            task = asyncio.create_task(self.deliver(send, recipients))
            self.tasks.add(task)
            task.add_done_callback(self.tasks.discard)
        return dict(ok=True, id=send.id)

    async def close(self, app):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    async def deliver(self, send, recipients):
        try:
            async with self.delivery_lock:
                for row in recipients:
                    await self.deliver_one(send, row)
                    await asyncio.sleep(0.1)
            await self.finish(send.id, "complete")
        except Exception:
            logging.error("Admin message %s interrupted", send.id)
            try:
                await self.finish(send.id, "interrupted")
            except Exception:
                logging.error("Cannot finalize admin message %s", send.id)

    async def finish(self, send_id, status):
        async def record(session):
            send = await session.get(AdminMessage, send_id)
            send.status = status

        await write(self.factory, record)

    async def deliver_one(self, send, row):
        customer_id = row["id"]
        receipt_id = (send.id, customer_id)

        async def begin(session):
            receipt = await session.get(MessageReceipt, receipt_id)
            current = await session.get(CustomerRecord, customer_id)
            if (
                not current
                or current.telegram_user_id != row["telegram_user_id"]
                or await session.get(MessageExclusion, customer_id)
            ):
                receipt.status = "skipped"
                return False
            receipt.status = "attempting"
            return True

        await asyncio.sleep(max(0, self.cooldown - monotonic()))
        if not await write(self.factory, begin):
            return
        status, message_id, error = await self.send_text(row["telegram_user_id"], send.body)

        async def record(session):
            receipt = await session.get(MessageReceipt, receipt_id)
            receipt.status, receipt.telegram_message_id, receipt.error_code = status, message_id, error
            if status == "blocked" and not await session.get(MessageExclusion, customer_id):
                session.add(MessageExclusion(customer_id=customer_id, reason="unreachable"))

        await write(self.factory, record)

    async def send_text(self, telegram_id, text):
        for attempt in range(2):
            try:
                message = await asyncio.wait_for(
                    self.bot.send_message(telegram_id, text, parse_mode=None, disable_web_page_preview=True), 25
                )
                if message.message_id:
                    return "delivered", message.message_id, None
                return "failed", None, "missing_receipt"
            except TelegramRetryAfter as exc:
                self.cooldown = monotonic() + max(1, exc.retry_after)
                if attempt:
                    return "failed", None, "rate_limited"
                await asyncio.sleep(max(0, self.cooldown - monotonic()))
            except TelegramForbiddenError:
                return "blocked", None, "forbidden"
            except TelegramAPIError as exc:
                if any(code in exc.message.lower() for code in ("deactivated", "bot was blocked", "chat not found")):
                    return "blocked", None, "unreachable"
                return "failed", None, "telegram_error"
            except Exception:
                return "failed", None, "delivery_uncertain"


async def interrupt_pending(factory):
    # The documented single webhook process never replays a queue after a crash.
    async def mark(session):
        await session.execute(update(AdminMessage).where(AdminMessage.status == "sending").values(status="interrupted"))

    await write(factory, mark)


async def history(session, send_id=None):
    query = select(AdminMessage).order_by(AdminMessage.id.desc()).limit(25)
    if send_id is not None:
        query = query.where(AdminMessage.id == send_id)
    sends = (await session.scalars(query)).all()
    counts: dict[int, Counter[str]] = {s.id: Counter() for s in sends}
    errors: dict[int, Counter[str]] = {s.id: Counter() for s in sends}
    r = MessageReceipt
    groups = await session.execute(
        select(r.send_id, r.status, r.error_code, func.count())
        .where(r.send_id.in_(counts.keys()))
        .group_by(r.send_id, r.status, r.error_code)
    )
    for key, status, error, count in groups:
        counts[key][status] += count
        if error:
            errors[key][error] += count
    result = []
    for s in sends:
        c = counts[s.id]
        result.append(
            dict(
                id=s.id,
                created_at=yangon(s.created_at).isoformat(),
                admin_id=s.admin_id,
                target_type=s.target_type,
                target=s.target,
                body=s.body,
                status=s.status,
                previewed=s.previewed,
                resolved=s.resolved,
                excluded=s.excluded,
                attempted=c["delivered"] + c["blocked"] + c["failed"] + c["attempting"],
                delivered=c["delivered"],
                blocked=c["blocked"],
                failed=c["failed"],
                skipped=c["skipped"],
                uncertain=c["attempting"] if s.status == "interrupted" else 0,
                errors=errors[s.id],
            )
        )
    return result
