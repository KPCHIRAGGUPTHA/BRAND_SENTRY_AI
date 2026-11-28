"""Notifier interface: one per channel. WhatsApp is a stub in v1 (no WhatsApp API)."""
from __future__ import annotations

from datetime import datetime

from gst.db.models import Notification
from gst.notify.email import EmailBackend, EmailMessage
from gst.notify.reminders import ReminderMessage


class Notifier:
    channel = "base"

    def send(self, db, business_id: int, message: ReminderMessage, now: datetime) -> None:  # pragma: no cover
        raise NotImplementedError


class EmailNotifier(Notifier):
    channel = "email"

    def __init__(self, backend: EmailBackend) -> None:
        self.backend = backend

    def send(self, db, business_id, message, now) -> None:
        self.backend.send(EmailMessage(to=message.to, cc=message.cc, subject=message.subject, body=message.body))


class InAppNotifier(Notifier):
    channel = "in_app"

    def send(self, db, business_id, message, now) -> None:
        db.add(Notification(business_id=business_id, subject=message.subject, body=message.body, created_at=now))


class WhatsAppNotifier(Notifier):
    """v2. Kept so the reminder runner already treats channels uniformly."""

    channel = "whatsapp"

    def send(self, db, business_id, message, now) -> None:
        raise NotImplementedError("WhatsApp reminders are planned for v2")
