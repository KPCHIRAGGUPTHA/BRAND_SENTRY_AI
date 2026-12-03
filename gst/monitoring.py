"""Error monitoring (Sentry free tier) with no personal or tax data in events.

Off unless GST_SENTRY_DSN is set. We never send request bodies, cookies, headers, query strings, user info or
local variables, and we scrub GSTINs, emails, phone numbers and secret URL tokens from everything else
(messages, exception values, breadcrumbs, URLs, tags) before an event leaves the server.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional

GSTIN = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b", re.IGNORECASE)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
TOKEN_PATHS = re.compile(r"(/(?:share|s|ca/accept|demo-login|r)/)[^/?#\s\"']+")


def scrub_text(text: str) -> str:
    text = TOKEN_PATHS.sub(r"\1[token]", text)
    text = GSTIN.sub("[gstin]", text)
    text = EMAIL.sub("[email]", text)
    return PHONE.sub("[phone]", text)


def _scrub(value: Any) -> Any:
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    if isinstance(value, dict):
        return {k: _scrub(v) for k, v in value.items()}
    return value


def before_send(event: Dict[str, Any], _hint: Optional[dict] = None) -> Dict[str, Any]:
    request = event.get("request") or {}
    event["request"] = {"method": request.get("method"), "url": scrub_text((request.get("url") or "").split("?")[0])}
    event.pop("user", None)
    event.pop("server_name", None)
    for exc in (event.get("exception") or {}).get("values", []):
        for frame in (exc.get("stacktrace") or {}).get("frames", []):
            frame.pop("vars", None)
    return _scrub(event)


def init_sentry(dsn: str, environment: str) -> None:  # pragma: no cover - needs network
    import sentry_sdk

    sentry_sdk.init(
        dsn=dsn, environment=environment, send_default_pii=False, include_local_variables=False,
        max_request_body_size="never", traces_sample_rate=0.0, before_send=before_send,
        before_breadcrumb=lambda crumb, hint: _scrub(crumb),
    )
