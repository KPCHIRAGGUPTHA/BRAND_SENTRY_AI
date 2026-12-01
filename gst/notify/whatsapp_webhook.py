"""WhatsApp webhook: signature check, delivery statuses, inbound messages.

v1 handles only delivery statuses and the STOP / START keywords (plus a once-a-day help reply).
Inbound messages go through `InboundRouter`, keyed by message type, so v1.5 can add handlers
(e.g. "document" for a GSTR-2B file, or a conversational handler for "text") without touching
signature checking, parsing, de-duplication or status handling.
"""
from __future__ import annotations

import hashlib
import hmac
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy import select

from gst.db.models import User, WhatsAppInbound, WhatsAppMessage
from gst.notify.whatsapp import WhatsAppService

logger = logging.getLogger("gst.whatsapp")

STOP_WORDS = {"stop", "unsubscribe", "stop all", "cancel", "opt out", "optout"}
START_WORDS = {"start", "subscribe", "unstop", "opt in", "optin"}
STATUS_ORDER = {"dry_run": 0, "failed": 0, "sent": 1, "delivered": 2, "read": 3}


def verify_signature(app_secret: str, raw_body: bytes, header: Optional[str]) -> bool:
    """Meta signs the raw request body: X-Hub-Signature-256: sha256=<hex HMAC-SHA256 with the app secret>."""
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[len("sha256="):])


@dataclass
class Inbound:
    wa_message_id: str
    from_phone: str
    type: str
    text: str  # only for type "text"; never stored in v1


@dataclass
class Context:
    db: Any
    service: WhatsAppService
    now: datetime


Handler = Callable[[Context, Inbound], str]  # returns a short outcome label, stored with the inbound record


class InboundRouter:
    def __init__(self) -> None:
        self.handlers: Dict[str, Handler] = {}

    def register(self, message_type: str, handler: Handler) -> None:
        self.handlers[message_type] = handler

    def dispatch(self, ctx: Context, msg: Inbound) -> str:
        handler = self.handlers.get(msg.type)
        return handler(ctx, msg) if handler else "unsupported_type"


def _users_with_phone(db, phone: str) -> List[User]:
    return list(db.execute(select(User).where(User.wa_phone == phone)).scalars())


def handle_text(ctx: Context, msg: Inbound) -> str:
    word = " ".join(msg.text.strip().lower().split())
    users = _users_with_phone(ctx.db, msg.from_phone)
    if word in STOP_WORDS:
        for u in users:
            u.wa_opt_out_at = ctx.now
        ctx.service.send_session_text(ctx.db, msg.from_phone, "stopped", ctx.now)
        return "stop"
    if word in START_WORDS:
        if not users:
            return "start_unknown_number"
        for u in users:  # messaging START to us is a clear request to receive messages again
            u.wa_opt_in_at, u.wa_opt_out_at = ctx.now, None
        ctx.service.send_session_text(ctx.db, msg.from_phone, "started", ctx.now)
        return "start"
    ref = f"help:{msg.from_phone}:{ctx.now.date().isoformat()}"
    if not ctx.service.already_sent(ctx.db, ref):
        ctx.service.send_session_text(ctx.db, msg.from_phone, "help", ctx.now, ref=ref)
    return "other_text"


def default_router() -> InboundRouter:
    router = InboundRouter()
    router.register("text", handle_text)
    # v1.5: router.register("document", handle_2b_upload); router.register("text", conversational_handler)
    return router


def _apply_status(db, status: Dict[str, Any], now: datetime) -> None:
    row = db.execute(select(WhatsAppMessage).where(WhatsAppMessage.wa_message_id == status.get("id"))).scalars().first()
    if row is None:
        return
    new = status.get("status", "")
    if new == "failed":
        errors = status.get("errors") or [{}]
        row.status, row.error = "failed", f"{errors[0].get('code', '')}: {errors[0].get('title', '')}"[:300]
    elif STATUS_ORDER.get(new, -1) > STATUS_ORDER.get(row.status, 0):  # statuses can arrive out of order
        row.status = new
    row.updated_at = now


def process_payload(db, payload: Dict[str, Any], service: WhatsAppService, now: datetime,
                    router: Optional[InboundRouter] = None) -> Dict[str, int]:
    router = router or default_router()
    counts = {"statuses": 0, "messages": 0, "duplicates": 0}
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for status in value.get("statuses", []):
                _apply_status(db, status, now)
                counts["statuses"] += 1
            for m in value.get("messages", []):
                wa_id = m.get("id", "")
                if not wa_id or db.execute(select(WhatsAppInbound.id).where(WhatsAppInbound.wa_message_id == wa_id)).first():
                    counts["duplicates"] += 1
                    continue
                msg = Inbound(wa_id, m.get("from", ""), m.get("type", ""), (m.get("text") or {}).get("body", ""))
                outcome = router.dispatch(Context(db, service, now), msg)
                db.add(WhatsAppInbound(wa_message_id=wa_id, from_phone=msg.from_phone, type=msg.type,
                                       outcome=outcome, received_at=now))
                counts["messages"] += 1
    db.commit()
    return counts
