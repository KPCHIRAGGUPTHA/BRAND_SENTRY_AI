"""SQLAlchemy models. Portable types only (SQLite locally, Postgres in production).

Every business-owned table has business_id; API code reaches rows only through the caller's business.
Timestamps are naive UTC; calendar dates (filing dates, periods) are IST dates.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    role: Mapped[str] = mapped_column(String(16), default="owner")  # owner | ca | admin
    locale: Mapped[str] = mapped_column(String(8), default="en")
    # WhatsApp: number with country code (digits only), explicit opt-in with timestamp + consent text version
    wa_phone: Mapped[str] = mapped_column(String(16), default="", index=True)
    wa_opt_in_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    wa_opt_out_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    wa_consent_version: Mapped[str] = mapped_column(String(16), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime)


class LoginCode(Base):
    __tablename__ = "login_codes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(254), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class AuthAttempt(Base):
    """One row per OTP request or verify, for rate limiting by email and IP."""

    __tablename__ = "auth_attempts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(8))  # request | verify
    email: Mapped[str] = mapped_column(String(254), index=True)
    ip: Mapped[str] = mapped_column(String(64), index=True)
    at: Mapped[datetime] = mapped_column(DateTime, index=True)


class Session(Base):
    __tablename__ = "sessions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class Business(Base):
    """One real business per owner in v1, plus at most one demo shop (is_demo) for "Try with demo data"."""

    __tablename__ = "businesses"
    __table_args__ = (UniqueConstraint("owner_user_id", "is_demo"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner_user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    name: Mapped[str] = mapped_column(String(120))
    gstin: Mapped[str] = mapped_column(String(15))
    state_code: Mapped[str] = mapped_column(String(2))
    business_type: Mapped[str] = mapped_column(String(24))
    turnover_band: Mapped[str] = mapped_column(String(16))
    filing_frequency: Mapped[str] = mapped_column(String(12), default="monthly")
    ca_name: Mapped[str] = mapped_column(String(120), default="")
    ca_email: Mapped[str] = mapped_column(String(254), default="")
    ca_phone: Mapped[str] = mapped_column(String(20), default="")
    first_period: Mapped[str] = mapped_column(String(7))
    explanations_enabled: Mapped[bool] = mapped_column(Boolean, default=False)  # opt-in to AI rewording
    created_at: Mapped[datetime] = mapped_column(DateTime)
    months = relationship("Month", back_populates="business", cascade="all, delete-orphan")


class Month(Base):
    __tablename__ = "months"
    __table_args__ = (UniqueConstraint("business_id", "period"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    period: Mapped[str] = mapped_column(String(7))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    gstr1_filed_on: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    gstr3b_filed_on: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    gstr1_is_nil: Mapped[bool] = mapped_column(Boolean, default=False)
    gstr3b_is_nil: Mapped[bool] = mapped_column(Boolean, default=False)
    gstr1_figures: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)   # manual entry, rupee strings
    gstr3b_figures: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime)
    business = relationship("Business", back_populates="months")


class Upload(Base):
    __tablename__ = "uploads"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    month_id: Mapped[int] = mapped_column(ForeignKey("months.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(24))  # purchase_register | sales_register | gstr2b
    filename: Mapped[str] = mapped_column(String(200))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    content_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(String(16))  # needs_mapping | ready | error
    header_fingerprint: Mapped[str] = mapped_column(String(32), default="")
    mapping: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    parse_summary: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)


class ColumnMapping(Base):
    __tablename__ = "column_mappings"
    __table_args__ = (UniqueConstraint("business_id", "kind", "fingerprint"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    fingerprint: Mapped[str] = mapped_column(String(32))
    mapping: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class CheckRun(Base):
    __tablename__ = "check_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    month_id: Mapped[int] = mapped_column(ForeignKey("months.id", ondelete="CASCADE"), index=True)
    run_at: Mapped[datetime] = mapped_column(DateTime)
    as_of: Mapped[date] = mapped_column(Date)
    overall: Mapped[str] = mapped_column(String(8))
    rules_version: Mapped[str] = mapped_column(String(32))
    report: Mapped[dict] = mapped_column(JSON)


class DueDateOverrideRow(Base):
    __tablename__ = "due_date_overrides"
    __table_args__ = (UniqueConstraint("return_type", "period", "due_date"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    return_type: Mapped[str] = mapped_column(String(8))
    period: Mapped[str] = mapped_column(String(7))
    due_date: Mapped[date] = mapped_column(Date)
    source_url: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime)


class Reminder(Base):
    __tablename__ = "reminders"
    __table_args__ = (UniqueConstraint("business_id", "period", "return_type", "days_from_due", "channel"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    period: Mapped[str] = mapped_column(String(7))
    return_type: Mapped[str] = mapped_column(String(8))
    days_from_due: Mapped[int] = mapped_column(Integer)
    channel: Mapped[str] = mapped_column(String(12))  # email | in_app
    sent_at: Mapped[datetime] = mapped_column(DateTime)


class Notification(Base):
    """In-app message (the bell); one per reminder, shown on the board."""

    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    subject: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    read_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class Event(Base):
    """Local product analytics (no third-party analytics in v1)."""

    __tablename__ = "events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(32), index=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    business_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    props: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    business_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(48))
    target: Mapped[str] = mapped_column(String(120), default="")
    ip: Mapped[str] = mapped_column(String(64), default="")
    at: Mapped[datetime] = mapped_column(DateTime)


class WaitlistEntry(Base):
    __tablename__ = "waitlist"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(254))
    reason: Mapped[str] = mapped_column(String(24))
    created_at: Mapped[datetime] = mapped_column(DateTime)


class CALink(Base):
    """A CA's read-only access to a client business, created by the owner's invite."""

    __tablename__ = "ca_links"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    ca_user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    invite_email: Mapped[str] = mapped_column(String(254), default="")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    status: Mapped[str] = mapped_column(String(12))  # invited | active | revoked
    created_at: Mapped[datetime] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    accepted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class ShareLink(Base):
    """Expiring read-only link to one check report (PDF/Excel downloadable, raw registers not)."""

    __tablename__ = "share_links"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    business_id: Mapped[int] = mapped_column(ForeignKey("businesses.id", ondelete="CASCADE"), index=True)
    check_run_id: Mapped[int] = mapped_column(ForeignKey("check_runs.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    views: Mapped[int] = mapped_column(Integer, default=0)


class WhatsAppMessage(Base):
    """Every WhatsApp send attempt (dry-run included), updated by delivery-status webhooks."""

    __tablename__ = "whatsapp_messages"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    business_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)
    to_phone: Mapped[str] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(12))          # template | text
    template: Mapped[str] = mapped_column(String(48))       # template key or session-reply key
    language: Mapped[str] = mapped_column(String(8))
    params: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    ref: Mapped[str] = mapped_column(String(80), default="", index=True)  # de-duplication key
    status: Mapped[str] = mapped_column(String(12))         # dry_run | sent | delivered | read | failed
    wa_message_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, unique=True)
    error: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime)


class WhatsAppInbound(Base):
    """Inbound message receipts. v1 keeps no message text, only what we did with it."""

    __tablename__ = "whatsapp_inbound"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wa_message_id: Mapped[str] = mapped_column(String(128), unique=True)
    from_phone: Mapped[str] = mapped_column(String(16), index=True)
    type: Mapped[str] = mapped_column(String(16))
    outcome: Mapped[str] = mapped_column(String(32))
    received_at: Mapped[datetime] = mapped_column(DateTime)
