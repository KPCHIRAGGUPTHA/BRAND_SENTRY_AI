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
    """WhatsApp goes through gst.notify.whatsapp.WhatsAppService (templates, consent, dry-run, email fallback);
    see gst.notify.runner for how channels are chosen."""

    channel = "whatsapp"

    def __init__(self, service) -> None:
        self.service = service

    def send(self, db, business_id, message, now) -> None:  # pragma: no cover - runner calls the service directly
        raise NotImplementedError("Use WhatsAppService.send_template with a template key")
