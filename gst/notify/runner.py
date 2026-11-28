"""Daily reminder job (called by GitHub Actions cron via POST /internal/reminders/run)."""
from __future__ import annotations

from typing import Dict, Sequence

from sqlalchemy import select

from gst.db.models import Business, Month, Reminder, User
from gst.notify.notifier import Notifier
from gst.notify.reminders import compose_reminder
from gst.rules import Period, ReturnType, RulesConfig, TurnoverBand, due_date, pending_reminder
from gst.services.months import current_due_period, overrides


def _periods(first: Period, last: Period):
    p = first
    while p <= last:
        yield p
        p = p.next()


def run_reminders(db, rules: RulesConfig, notifiers: Sequence[Notifier], today, now) -> Dict[str, int]:
    """Send at most one reminder per return per business per day, on every channel. Idempotent."""
    ovs = overrides(db)
    sent = 0
    last = current_due_period(today)
    businesses = db.execute(select(Business).where(Business.is_demo.is_(False))).scalars().all()
    for business in businesses:
        owner = db.get(User, business.owner_user_id)
        months = {m.period: m for m in db.execute(select(Month).where(Month.business_id == business.id)).scalars()}
        for period in _periods(Period.parse(business.first_period), last):
            month = months.get(str(period))
            for rtype in (ReturnType.GSTR1, ReturnType.GSTR3B):
                prefix = rtype.value.lower()
                filed = getattr(month, f"{prefix}_filed_on", None) if month else None
                due = due_date(rules, rtype, period, ovs)
                done = {r.days_from_due for r in db.execute(select(Reminder).where(
                    Reminder.business_id == business.id, Reminder.period == str(period),
                    Reminder.return_type == rtype.value, Reminder.channel == "email",
                )).scalars()}
                slot = pending_reminder(rules, due, today, sorted(done), filed=filed is not None)
                if slot is None:
                    continue
                message = compose_reminder(
                    rules, due=due, slot=slot, as_of=today, business_name=business.name, owner_email=owner.email,
                    turnover_band=TurnoverBand(business.turnover_band),
                    is_nil=bool(getattr(month, f"{prefix}_is_nil", False)) if month else False,
                    ca_email=business.ca_email or None, locale=owner.locale,
                )
                for notifier in notifiers:
                    notifier.send(db, business.id, message, now)
                    db.add(Reminder(business_id=business.id, period=str(period), return_type=rtype.value,
                                    days_from_due=slot.days_from_due, channel=notifier.channel, sent_at=now))
                sent += 1
        db.commit()
    return {"businesses": len(businesses), "reminders_sent": sent}
