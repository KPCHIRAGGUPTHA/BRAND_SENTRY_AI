"""HTTP hardening: CSRF check, security headers, request-size limits, rate limits.

CSRF: the session cookie is SameSite=Lax, and every state-changing API call must also carry the header
`X-Requested-With: notice-shield`. Browsers can't add custom headers to cross-site form posts, and our API
allows no cross-origin requests, so a forged request can't include it. If an Origin header is present it
must be our own. Exempt: the signed Meta webhook and the secret-protected internal cron endpoint.
"""
from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Callable, Deque, Dict, Optional, Tuple
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse

CSRF_HEADER, CSRF_VALUE = "x-requested-with", "notice-shield"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
CSRF_EXEMPT = ("/api/v1/webhooks/", "/api/v1/internal/")
MAX_UPLOAD_BODY = 6 * 1024 * 1024      # 5 MB file + multipart overhead
MAX_OTHER_BODY = 256 * 1024

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'; "
       "object-src 'none'")


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}".lower() if parts.scheme and parts.netloc else ""


def csrf_problem(request: Request, public_base_url: str) -> Optional[str]:
    if request.method not in UNSAFE or not request.url.path.startswith("/api/"):
        return None
    if request.url.path.startswith(CSRF_EXEMPT):
        return None
    if request.headers.get(CSRF_HEADER, "").lower() != CSRF_VALUE:
        return "csrf_header_missing"
    origin = request.headers.get("origin")
    if origin:
        allowed = {_origin(public_base_url), _origin(str(request.base_url))}
        if origin.lower().rstrip("/") not in allowed:
            return "bad_origin"
    return None


def security_headers(response, production: bool) -> None:
    h = response.headers
    h["X-Robots-Tag"] = "noindex, nofollow, noarchive"
    h["Referrer-Policy"] = "no-referrer"
    h["X-Content-Type-Options"] = "nosniff"
    h["X-Frame-Options"] = "DENY"
    h["Content-Security-Policy"] = CSP
    h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=()"
    h["Cross-Origin-Opener-Policy"] = "same-origin"
    if production:
        h["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"


class BodySizeLimit:
    """ASGI middleware: reject bodies over the limit, whether or not Content-Length is sent."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = MAX_UPLOAD_BODY if scope["path"].endswith("/uploads") else MAX_OTHER_BODY
        for name, value in scope.get("headers", []):
            if name == b"content-length" and value.isdigit() and int(value) > limit:
                return await JSONResponse({"detail": "request_too_large", "max_bytes": limit}, status_code=413)(scope, receive, send)
        seen = 0

        async def limited_receive():
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    raise HTTPException(413, detail="request_too_large")
            return message

        try:
            await self.app(scope, limited_receive, send)
        except HTTPException as exc:
            if exc.status_code != 413:
                raise
            await JSONResponse({"detail": "request_too_large", "max_bytes": limit}, status_code=413)(scope, receive, send)


class RateLimiter:
    """In-memory sliding window (one Render instance in v1; move to Postgres/Redis if we ever run several)."""

    def __init__(self) -> None:
        self.hits: Dict[Tuple[str, str], Deque[float]] = defaultdict(deque)

    def allow(self, bucket: str, key: str, limit: int, window_s: float, now: float) -> bool:
        q = self.hits[(bucket, key)]
        while q and q[0] <= now - window_s:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


def rate_limit(bucket: str, per_hour: int, by: str = "ip") -> Callable:
    """FastAPI dependency. by="ip" or "session" (the session cookie, falling back to IP)."""

    def dependency(request: Request) -> None:
        from gst.api.deps import SESSION_COOKIE, client_ip

        s = request.app.state
        key = client_ip(request)
        if by == "session":
            key = request.cookies.get(SESSION_COOKIE) or key
        now = s.clock.now_utc().timestamp() if hasattr(s.clock, "now_utc") else time.time()
        if not s.rate_limiter.allow(bucket, key, per_hour, 3600, now):
            raise HTTPException(429, detail="rate_limited", headers={"Retry-After": "3600"})

    return Depends(dependency)
