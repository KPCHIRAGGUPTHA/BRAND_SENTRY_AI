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


class ResendEmailBackend(EmailBackend):  # pragma: no cover - wired when the domain exists
    def __init__(self, api_key: str, sender: str) -> None:
        self.api_key, self.sender = api_key, sender

    def send(self, message: EmailMessage) -> None:
        raise NotImplementedError("Resend is configured once the sending domain is ready (DECISIONS D9)")


def make_email_backend(name: str) -> EmailBackend:
    if name == "console":
        return ConsoleEmailBackend()
    raise ValueError(f"Email backend '{name}' is not available yet; use 'console'")
