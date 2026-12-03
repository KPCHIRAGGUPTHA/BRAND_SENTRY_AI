"""Email one-time codes and sessions.

- 6-digit code, valid 10 minutes, at most 5 tries; a new request cancels older codes.
- Rate limits per email and per IP (requests and verifies), counted from auth_attempts.
- Codes and session tokens are stored only as keyed hashes.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import timedelta
from typing import Optional, Tuple

from sqlalchemy import func, select, update

from gst.branding import PRODUCT_NAME
from gst.clock import Clock
from gst.db.models import AuthAttempt, LoginCode, Session, User
from gst.notify.email import EmailBackend, EmailMessage
from gst.security.crypto import constant_time_equal, keyed_hash, new_otp, new_token
from gst.settings import Settings

EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,24}$")


class AuthError(Exception):
    def __init__(self, code: str, status: int = 400, **extra):
        super().__init__(code)
        self.code, self.status, self.extra = code, status, extra


def normalize_email(email: str) -> str:
    value = (email or "").strip().lower()
    if not EMAIL_RE.match(value):
        raise AuthError("invalid_email", 422)
    return value


def _count(db, kind: str, since, *, email: Optional[str] = None, ip: Optional[str] = None) -> int:
    q = select(func.count()).select_from(AuthAttempt).where(AuthAttempt.kind == kind, AuthAttempt.at >= since)
    if email is not None:
        q = q.where(AuthAttempt.email == email)
    if ip is not None:
        q = q.where(AuthAttempt.ip == ip)
    return db.execute(q).scalar_one()


def request_code(db, settings: Settings, clock: Clock, email_backend: EmailBackend, email: str, ip: str) -> None:
    email = normalize_email(email)
    now = clock.now_utc()
    hour_ago = now - timedelta(hours=1)
    if _count(db, "request", hour_ago, email=email) >= settings.otp_requests_per_email_per_hour:
        raise AuthError("rate_limited", 429, scope="email")
    if _count(db, "request", hour_ago, ip=ip) >= settings.otp_requests_per_ip_per_hour:
        raise AuthError("rate_limited", 429, scope="ip")
    db.add(AuthAttempt(kind="request", email=email, ip=ip, at=now))

    db.execute(update(LoginCode).where(LoginCode.email == email, LoginCode.used_at.is_(None)).values(used_at=now))
    code = new_otp(settings.otp_digits)
    db.add(LoginCode(
        email=email,
        code_hash=keyed_hash(settings.secret_key, "otp", email, code),
        created_at=now,
        expires_at=now + timedelta(minutes=settings.otp_ttl_minutes),
        attempts=0,
    ))
    db.commit()
    try:
        email_backend.send(EmailMessage(
            to=(email,),
            subject=f"Your {PRODUCT_NAME} code: {code}",
            body=(f"Your sign-in code is {code}.\n\nIt works for {settings.otp_ttl_minutes} minutes. "
                  f"If you didn't ask for it, you can ignore this email.\n\n— {PRODUCT_NAME}"),
        ))
    except Exception as exc:  # provider down or rejecting: tell the user, don't 500
        raise AuthError("email_unavailable", 503) from exc


@dataclass
class LoginResult:
    user: User
    token: str
    new_user: bool


def verify_code(db, settings: Settings, clock: Clock, email: str, code: str, ip: str) -> LoginResult:
    email = normalize_email(email)
    now = clock.now_utc()
    if _count(db, "verify", now - timedelta(hours=1), ip=ip) >= settings.otp_verifies_per_ip_per_hour:
        raise AuthError("rate_limited", 429, scope="ip")
    db.add(AuthAttempt(kind="verify", email=email, ip=ip, at=now))
    db.commit()

    row = db.execute(
        select(LoginCode).where(LoginCode.email == email, LoginCode.used_at.is_(None)).order_by(LoginCode.id.desc())
    ).scalars().first()
    if row is None or row.expires_at < now:
        raise AuthError("code_expired")
    if row.attempts >= settings.otp_max_attempts:
        row.used_at = now
        db.commit()
        raise AuthError("too_many_attempts")
    row.attempts += 1
    code = (code or "").strip()
    if not constant_time_equal(row.code_hash, keyed_hash(settings.secret_key, "otp", email, code)):
        left = settings.otp_max_attempts - row.attempts
        if left <= 0:
            row.used_at = now
        db.commit()
        raise AuthError("wrong_code", attempts_left=max(left, 0))
    row.used_at = now

    user = db.execute(select(User).where(User.email == email)).scalars().first()
    new_user = user is None
    if new_user:
        user = User(email=email, role="owner", locale="en", created_at=now)
        db.add(user)
        db.flush()
    token = create_session(db, settings, user, now)
    return LoginResult(user, token, new_user)


def create_session(db, settings: Settings, user: User, now) -> str:
    token = new_token()
    db.add(Session(
        user_id=user.id,
        token_hash=keyed_hash(settings.secret_key, "session", token),
        created_at=now,
        expires_at=now + timedelta(days=settings.session_days),
    ))
    db.commit()
    return token


def user_for_token(db, settings: Settings, clock: Clock, token: Optional[str]) -> Optional[Tuple[User, Session]]:
    if not token:
        return None
    row = db.execute(
        select(Session).where(Session.token_hash == keyed_hash(settings.secret_key, "session", token))
    ).scalars().first()
    if row is None or row.revoked_at is not None or row.expires_at < clock.now_utc():
        return None
    user = db.get(User, row.user_id)
    return (user, row) if user else None
