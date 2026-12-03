"""Email backends. Console until the Resend domain is ready (D9)."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import List, Tuple

logger = logging.getLogger("gst.email")


@dataclass(frozen=True)
class EmailMessage:
    to: Tuple[str, ...]
    subject: str
    body: str
    cc: Tuple[str, ...] = ()


class EmailBackend:
    def send(self, message: EmailMessage) -> None:  # pragma: no cover - interface
        raise NotImplementedError


class ConsoleEmailBackend(EmailBackend):
    """Prints emails to the server log and keeps them in memory (tests read `sent`)."""

    def __init__(self) -> None:
        self.sent: List[EmailMessage] = []

    def send(self, message: EmailMessage) -> None:
        self.sent.append(message)
        logger.warning(
            "EMAIL (console backend)\nTo: %s\nCc: %s\nSubject: %s\n\n%s\n",
            ", ".join(message.to), ", ".join(message.cc), message.subject, message.body,
        )


class ResendEmailBackend(EmailBackend):
    """Resend HTTP API. Needs GST_RESEND_API_KEY and a verified sending domain for GST_EMAIL_FROM."""

    URL = "https://api.resend.com/emails"

    def __init__(self, api_key: str, sender: str, transport=None, timeout: float = 10.0) -> None:
        if not api_key or not sender:
            raise ValueError("Resend needs GST_RESEND_API_KEY and GST_EMAIL_FROM")
        self.api_key, self.sender, self.transport, self.timeout = api_key, sender, transport, timeout

    def send(self, message: EmailMessage) -> None:
        import httpx

        payload = {"from": self.sender, "to": list(message.to), "subject": message.subject, "text": message.body}
        if message.cc:
            payload["cc"] = list(message.cc)
        with httpx.Client(timeout=self.timeout, transport=self.transport) as c:
            r = c.post(self.URL, json=payload, headers={"Authorization": f"Bearer {self.api_key}"})
        if r.status_code >= 400:
            # Never log the message body (it may hold a sign-in code); status only.
            logger.error("Resend rejected an email: HTTP %s", r.status_code)
            raise RuntimeError(f"email_send_failed:{r.status_code}")


def make_email_backend(name: str, api_key: str = "", sender: str = "") -> EmailBackend:
    if name == "console":
        return ConsoleEmailBackend()
    if name == "resend":
        return ResendEmailBackend(api_key, sender)
    raise ValueError(f"Unknown email backend '{name}' (use console or resend)")
