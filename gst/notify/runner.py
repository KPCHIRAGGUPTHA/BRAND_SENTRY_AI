"""Daily reminder job (called by GitHub Actions cron via POST /internal/reminders/run).

Per reminder, by channel:
  in-app    always
  WhatsApp  owner, if opted in; on overdue reminders also the linked CA, if the CA opted in
  email     whoever WhatsApp didn't reach: the owner if WhatsApp wasn't used or failed (dry-run counts as not
            sent), and on overdue reminders the CA's email if the CA wasn't reached on WhatsApp
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple

from sqlalchemy import select

from gst.db.models import Business, CALink, Month, Notification, Reminder, User
from gst.notify.email import EmailBackend, EmailMessage
from gst.notify.reminders import compose_reminder
from gst.notify.whatsapp import WhatsAppService
from gst.rules import Period, ReturnType, RulesConfig, TurnoverBand, due_date, pending_reminder
from gst.services.months import current_due_period, overrides
from gst.text.format import format_date, format_inr, period_label
from gst.text.i18n import t


def _periods(first: Period, last: Period):
    p = first
    while p <= last:
        yield p
        p = p.next()


def _active_ca(db, business: Business) -> Optional[User]:
    link = db.execute(select(CALink).where(CALink.business_id == business.id, CALink.status == "active")).scalars().first()
    return db.get(User, link.ca_user_id) if link else None


def run_reminders(db, rules: RulesConfig, email_backend: EmailBackend, whatsapp: Optional[WhatsAppService],
                  today, now) -> Dict[str, int]:
    """At most one reminder per return per business per day. Idempotent (the in-app record marks it sent)."""
    ovs = overrides(db)
    counts = {"reminders_sent": 0, "whatsapp": 0, "email": 0}
    last = current_due_period(today)
    businesses = db.execute(select(Business).where(Business.is_demo.is_(False))).scalars().all()
    for business in businesses:
        owner = db.get(User, business.owner_user_id)
        ca_user = _active_ca(db, business)
        months = {m.period: m for m in db.execute(select(Month).where(Month.business_id == business.id)).scalars()}
        for period in _periods(Period.parse(business.first_period), last):
            month = months.get(str(period))
            for rtype in (ReturnType.GSTR1, ReturnType.GSTR3B):
                prefix = rtype.value.lower()
                filed = getattr(month, f"{prefix}_filed_on", None) if month else None
                due = due_date(rules, rtype, period, ovs)
                done = {r.days_from_due for r in db.execute(select(Reminder).where(
                    Reminder.business_id == business.id, Reminder.period == str(period),
                    Reminder.return_type == rtype.value, Reminder.channel == "in_app",
                )).scalars()}
                slot = pending_reminder(rules, due, today, sorted(done), filed=filed is not None)
                if slot is None:
                    continue
                message = compose_reminder(
                    rules, due=due, slot=slot, as_of=today, business_name=business.name, owner_email=owner.email,
                    turnover_band=TurnoverBand(business.turnover_band),
                    is_nil=bool(getattr(month, f"{prefix}_is_nil", False)) if month else False,
                    ca_email=business.ca_email or (ca_user.email if ca_user else None), locale=owner.locale,
                )
                channels = _deliver(db, business, owner, ca_user, message, slot.overdue, period, rtype, due, email_backend, whatsapp, now)
                for channel in channels:
                    db.add(Reminder(business_id=business.id, period=str(period), return_type=rtype.value,
                                    days_from_due=slot.days_from_due, channel=channel, sent_at=now))
                counts["reminders_sent"] += 1
                counts["whatsapp"] += "whatsapp" in channels
                counts["email"] += "email" in channels
        db.commit()
    counts["businesses"] = len(businesses)
    return counts


def _deliver(db, business, owner, ca_user, message, overdue, period, rtype, due, email_backend, whatsapp, now) -> Tuple[str, ...]:
    channels = ["in_app"]
    db.add(Notification(business_id=business.id, subject=message.subject, body=message.body, created_at=now))

    owner_wa = ca_wa = False
    if whatsapp is not None:
        rname, plabel = t(f"return.{rtype.value}"), period_label(period)
        fee = format_inr(message.late_fee.total_paise) if message.late_fee else ""
        if overdue:
            owner_wa = whatsapp.send_template(db, owner, business.id, "overdue_reminder",
                                              [business.name, rname, plabel, format_date(due.date), fee], now)
            if ca_user is not None:
                ca_wa = whatsapp.send_template(db, ca_user, business.id, "ca_overdue_copy",
                                               [business.name, rname, plabel, str(message.late_fee.days_late), fee], now)
        else:
            owner_wa = whatsapp.send_template(db, owner, business.id, "due_reminder",
                                              [business.name, rname, plabel, format_date(due.date)], now)
    if owner_wa:
        channels.append("whatsapp")

    to = () if owner_wa else message.to
    cc = message.cc if (overdue and not ca_wa) else ()
    if to or cc:
        email_backend.send(EmailMessage(to=to or cc, cc=cc if to else (), subject=message.subject, body=message.body))
        channels.append("email")
    return tuple(channels)
