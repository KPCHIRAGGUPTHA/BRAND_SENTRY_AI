"""Builds reminder messages (subject, body, recipients). Pure: sending is a Notifier's job (M3)."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Optional, Tuple

from gst.branding import DISCLAIMER, PRODUCT_NAME
from gst.rules import DueDate, ReminderSlot, RulesConfig, TurnoverBand, late_fee
from gst.rules.fees import LateFeeEstimate
from gst.text.format import format_date, format_inr, period_label
from gst.text.i18n import t


@dataclass(frozen=True)
class ReminderMessage:
    to: Tuple[str, ...]
    cc: Tuple[str, ...]
    subject: str
    body: str
    days_from_due: int
    late_fee: Optional[LateFeeEstimate]  # running estimate on overdue reminders


def compose_reminder(
    rules: RulesConfig,
    *,
    due: DueDate,
    slot: ReminderSlot,
    as_of: date,
    business_name: str,
    owner_email: str,
    turnover_band: TurnoverBand,
    is_nil: bool = False,
    ca_email: Optional[str] = None,
    locale: str = "en",
) -> ReminderMessage:
    """Reminder text for one slot.

    Overdue reminders show the running late fee and copy the linked CA (if any), so the person
    who files sees it too. Reminders before the due date go to the owner only.
    """
    fee_rule = late_fee(rules, due, None, as_of, is_nil=is_nil, turnover_band=turnover_band)
    common = dict(
        business_name=business_name,
        return_name=t(f"return.{due.return_type.value}", locale),
        period=period_label(due.period),
        due_date=format_date(due.date),
        per_day=format_inr(fee_rule.per_day_paise),
        cap=format_inr(fee_rule.cap_paise),
        product_name=PRODUCT_NAME,
    )

    if slot.overdue:
        trend_key = "reminder.fee_trend.capped" if fee_rule.total_paise >= fee_rule.cap_paise else "reminder.fee_trend.growing"
        subject = t("reminder.subject.overdue", locale, days_late=fee_rule.days_late, **common)
        body = t(
            "reminder.body.overdue",
            locale,
            days_late=fee_rule.days_late,
            late_fee=format_inr(fee_rule.total_paise),
            fee_trend=t(trend_key, locale, **common),
            **common,
        )
        cc: Tuple[str, ...] = (ca_email,) if ca_email else ()
        estimate: Optional[LateFeeEstimate] = fee_rule
    elif slot.days_from_due == 0:
        subject = t("reminder.subject.due_today", locale, **common)
        body = t("reminder.body.due_today", locale, **common)
        cc, estimate = (), None
    else:
        days_left = (due.date - as_of).days
        subject = t("reminder.subject.before", locale, **common)
        body = t("reminder.body.before", locale, days_left=days_left, **common)
        cc, estimate = (), None

    body = body + "\n\n" + t("reminder.footer", locale, disclaimer=DISCLAIMER, product_name=PRODUCT_NAME)
    return ReminderMessage(
        to=(owner_email,),
        cc=cc,
        subject=subject,
        body=body,
        days_from_due=slot.days_from_due,
        late_fee=estimate,
    )
