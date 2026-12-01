"""WhatsApp Cloud API (direct, no BSP): templates, phone numbers, consent, sending with dry-run.

Modes
  dry_run (default)  log the message and record it as status "dry_run". It does NOT count as delivered, so
                     callers fall back to email. Safe until Meta credentials exist.
  live               POST to graph.facebook.com/<version>/<phone_number_id>/messages with the access token.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import yaml
from sqlalchemy import select

from gst.db.models import User, WhatsAppMessage

logger = logging.getLogger("gst.whatsapp")
TEMPLATES_PATH = Path(__file__).with_name("whatsapp_templates.yaml")
_VAR = re.compile(r"\{\{(\d+)\}\}")


# --- phone numbers & consent ---------------------------------------------------------------------------

class PhoneError(ValueError):
    pass


def normalize_phone(raw: str) -> str:
    """Indian mobile numbers only in v1. Returns digits with country code, e.g. '919800000000'."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 10 and digits[0] in "6789":
        digits = "91" + digits
    elif len(digits) == 11 and digits.startswith("0") and digits[1] in "6789":
        digits = "91" + digits[1:]
    if not (len(digits) == 12 and digits.startswith("91") and digits[2] in "6789"):
        raise PhoneError("Please enter a 10-digit Indian mobile number")
    return digits


def mask_phone(phone: str) -> str:
    return f"+{phone[:2]} ••••• {phone[-5:]}" if phone else ""


def opted_in(user: Optional[User]) -> bool:
    if user is None or not user.wa_phone or user.wa_opt_in_at is None:
        return False
    return user.wa_opt_out_at is None or user.wa_opt_out_at < user.wa_opt_in_at


# --- templates -----------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Templates:
    raw: Dict[str, Any]

    @classmethod
    def load(cls, path: Path = TEMPLATES_PATH) -> "Templates":
        t = cls(yaml.safe_load(path.read_text(encoding="utf-8")))
        problems = t.validate()
        if problems:
            raise ValueError("whatsapp_templates.yaml: " + "; ".join(problems))
        return t

    def validate(self) -> List[str]:
        problems = []
        for key, tpl in self.raw["templates"].items():
            n = len(tpl["params"])
            if len(tpl["samples"]) != n:
                problems.append(f"{key}: {n} params but {len(tpl['samples'])} samples")
            for lang, body in tpl["body"].items():
                if body is None:
                    continue
                nums = [int(x) for x in _VAR.findall(body)]
                if sorted(set(nums)) != list(range(1, n + 1)):
                    problems.append(f"{key}/{lang}: variables {nums} don't match {n} params")
                stripped = body.strip()
                if stripped.startswith("{{") or stripped.endswith("}}"):
                    problems.append(f"{key}/{lang}: body must not start or end with a variable")
                if re.search(r"\}\}\s*\{\{", body):
                    problems.append(f"{key}/{lang}: adjacent variables")
                if len(body) > 1024:
                    problems.append(f"{key}/{lang}: body longer than 1024 characters")
            if tpl.get("category") != "UTILITY":
                problems.append(f"{key}: category must be UTILITY")
        return problems

    @property
    def consent_version(self) -> str:
        return str(self.raw["consent"]["version"])

    def consent_text(self, locale: str = "en") -> str:
        return self.raw["consent"].get(locale) or self.raw["consent"]["en"]

    def language_for(self, key: str, locale: str) -> str:
        """User's language if that template has an approved body in it, else English."""
        body = self.raw["templates"][key]["body"]
        return locale if body.get(locale) else "en"

    def meta_code(self, lang: str) -> str:
        return self.raw["languages"][lang]["meta_code"]

    def render(self, key: str, lang: str, params: Sequence[str]) -> str:
        tpl = self.raw["templates"][key]
        body = tpl["body"][lang]
        return _VAR.sub(lambda m: str(params[int(m.group(1)) - 1]), body)

    def session_reply(self, key: str, locale: str = "en") -> str:
        r = self.raw["session_replies"][key]
        return r.get(locale) or r["en"]


@lru_cache(maxsize=1)
def default_templates() -> Templates:
    return Templates.load()


# --- client -------------------------------------------------------------------------------------------------

@dataclass
class SendResult:
    ok: bool                # True only when Meta accepted the message (never in dry-run)
    status: str             # sent | dry_run | failed
    wa_message_id: Optional[str] = None
    error: Optional[str] = None


class WhatsAppClient:
    def __init__(self, mode: str = "dry_run", token: str = "", phone_number_id: str = "", api_version: str = "v21.0",
                 transport=None, timeout: float = 10.0):
        if mode not in ("dry_run", "live"):
            raise ValueError("WhatsApp mode must be dry_run or live")
        self.mode, self.token, self.phone_number_id, self.api_version = mode, token, phone_number_id, api_version
        self.transport, self.timeout = transport, timeout

    def _post(self, payload: Dict[str, Any]) -> SendResult:
        if self.mode == "dry_run":
            logger.warning("WHATSAPP (dry-run) %s", payload)
            return SendResult(False, "dry_run")
        import httpx

        url = f"https://graph.facebook.com/{self.api_version}/{self.phone_number_id}/messages"
        try:
            with httpx.Client(timeout=self.timeout, transport=self.transport) as c:
                r = c.post(url, json=payload, headers={"Authorization": f"Bearer {self.token}"})
            data = r.json()
            if r.status_code >= 400 or "error" in data:
                err = data.get("error", {})
                return SendResult(False, "failed", error=f"{err.get('code', r.status_code)}: {err.get('message', 'error')}"[:300])
            return SendResult(True, "sent", wa_message_id=data["messages"][0]["id"])
        except Exception as exc:  # network, JSON, timeouts: fall back to email
            return SendResult(False, "failed", error=str(exc)[:300])

    def send_template(self, to: str, meta_name: str, language_code: str, body_params: Sequence[str],
                      button_suffix: Optional[str] = None) -> SendResult:
        components: List[Dict[str, Any]] = [
            {"type": "body", "parameters": [{"type": "text", "text": str(p)} for p in body_params]}]
        if button_suffix is not None:
            components.append({"type": "button", "sub_type": "url", "index": "0",
                               "parameters": [{"type": "text", "text": button_suffix}]})
        return self._post({"messaging_product": "whatsapp", "to": to, "type": "template",
                           "template": {"name": meta_name, "language": {"code": language_code}, "components": components}})

    def send_text(self, to: str, text: str) -> SendResult:
        """Free-form text: only valid inside the 24-hour window after the person messaged us."""
        return self._post({"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": text}})


# --- service ---------------------------------------------------------------------------------------------------

class WhatsAppService:
    """Sends only to people who opted in, records every attempt, never raises."""

    def __init__(self, client: WhatsAppClient, templates: Optional[Templates] = None):
        self.client = client
        self.templates = templates or default_templates()

    @property
    def mode(self) -> str:
        return self.client.mode

    def send_template(self, db, user: Optional[User], business_id: Optional[int], key: str, params: Sequence[str],
                      now: datetime, button_suffix: Optional[str] = None, ref: str = "") -> bool:
        """True only if WhatsApp actually accepted the message; False means 'use another channel'."""
        if not opted_in(user):
            return False
        lang = self.templates.language_for(key, user.locale)
        tpl = self.templates.raw["templates"][key]
        result = self.client.send_template(user.wa_phone, tpl["meta_name"], self.templates.meta_code(lang),
                                           params, button_suffix)
        db.add(WhatsAppMessage(
            user_id=user.id, business_id=business_id, to_phone=user.wa_phone, kind="template", template=key,
            language=lang, params=list(map(str, params)), ref=ref, status=result.status,
            wa_message_id=result.wa_message_id, error=result.error, created_at=now, updated_at=now,
        ))
        return result.ok

    def send_session_text(self, db, to_phone: str, key: str, now: datetime, ref: str = "") -> bool:
        text = self.templates.session_reply(key)
        result = self.client.send_text(to_phone, text)
        db.add(WhatsAppMessage(user_id=None, business_id=None, to_phone=to_phone, kind="text", template=key,
                               language="en", params=None, ref=ref, status=result.status,
                               wa_message_id=result.wa_message_id, error=result.error, created_at=now, updated_at=now))
        return result.ok

    def already_sent(self, db, ref: str) -> bool:
        return db.execute(select(WhatsAppMessage.id).where(WhatsAppMessage.ref == ref)).first() is not None
