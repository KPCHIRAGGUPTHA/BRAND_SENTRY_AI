"""Delete-my-data: remove everything tied to a person, keep one anonymised audit entry.

Removed: their businesses (real and demo) and through them months, typed figures, uploads, column mappings,
check runs (findings), share links, CA links, reminders and in-app notifications; CA links where they are the
CA; WhatsApp message logs and inbound receipts for their number; sign-in codes, sign-in attempts, sessions,
waitlist entries, product events and audit entries about them; then the user row itself.
Kept: a single audit entry {action: "account_deleted"} with no user id, business id, IP or target.
Backups: Neon keeps history for its restore window, after which deleted data is gone (docs/DEPLOY.md).
"""
from __future__ import annotations

from datetime import datetime
from typing import Dict

from sqlalchemy import delete, or_, select

from gst.db.models import (
    AuditLog, AuthAttempt, Business, CALink, Event, LoginCode, Session, User, WaitlistEntry, WhatsAppInbound,
    WhatsAppMessage,
)


def delete_account(db, user: User, now: datetime) -> Dict[str, int]:
    business_ids = [b for (b,) in db.execute(select(Business.id).where(Business.owner_user_id == user.id))]
    counts: Dict[str, int] = {"businesses": len(business_ids)}

    def run(name, stmt):
        counts[name] = db.execute(stmt).rowcount or 0

    # No foreign key on these: delete explicitly.
    run("whatsapp_messages", delete(WhatsAppMessage).where(or_(
        WhatsAppMessage.user_id == user.id,
        WhatsAppMessage.business_id.in_(business_ids) if business_ids else False,
        WhatsAppMessage.to_phone == user.wa_phone if user.wa_phone else False,
    )))
    if user.wa_phone:
        others = db.execute(select(User.id).where(User.wa_phone == user.wa_phone, User.id != user.id)).first()
        if others is None:  # the number belongs only to this person
            run("whatsapp_inbound", delete(WhatsAppInbound).where(WhatsAppInbound.from_phone == user.wa_phone))
    run("events", delete(Event).where(or_(Event.user_id == user.id,
                                          Event.business_id.in_(business_ids) if business_ids else False)))
    run("audit_log", delete(AuditLog).where(or_(AuditLog.user_id == user.id,
                                                AuditLog.business_id.in_(business_ids) if business_ids else False)))
    run("login_codes", delete(LoginCode).where(LoginCode.email == user.email))
    run("auth_attempts", delete(AuthAttempt).where(AuthAttempt.email == user.email))
    run("waitlist", delete(WaitlistEntry).where(WaitlistEntry.email == user.email))

    # Foreign keys cascade from here: businesses -> months, uploads, check runs, share links, CA links,
    # column mappings, reminders, notifications; user -> sessions, CA links where they are the CA.
    run("ca_links_as_ca", delete(CALink).where(CALink.ca_user_id == user.id))
    run("sessions", delete(Session).where(Session.user_id == user.id))
    for business in db.execute(select(Business).where(Business.id.in_(business_ids))).scalars() if business_ids else []:
        db.delete(business)
    db.flush()
    db.delete(user)
    db.add(AuditLog(user_id=None, business_id=None, action="account_deleted", target="", ip="", at=now))
    db.commit()
    return counts
