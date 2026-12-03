"""Months: board, filing status, figures, and running the checks."""
from __future__ import annotations

import json
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select

from gst.checks import BusinessProfile, MonthInputs, run_checks
from gst.checks.findings import worst
from gst.checks.status import check_return_status
from gst.db.models import Business, CheckRun, DueDateOverrideRow, Month
from gst.parsers.manual import ManualEntryError, parse_gstr1_manual, parse_gstr3b_manual
from gst.rules import DueDateOverride, Light, Period, ReturnType, RulesConfig, TurnoverBand
from gst.security.crypto import FileCipher
from gst.services.uploads import load_documents, uploads_for_month
from gst.text.findings import return_line
from gst.text.format import period_label

BOARD_MONTHS = 6


def current_due_period(today: date) -> Period:
    """The month whose returns are due this month (i.e. last month)."""
    p = Period.of(today)
    return Period(p.year - 1, 12) if p.month == 1 else Period(p.year, p.month - 1)


def overrides(db) -> Tuple[DueDateOverride, ...]:
    rows = db.execute(select(DueDateOverrideRow)).scalars()
    return tuple(DueDateOverride(ReturnType(r.return_type), Period.parse(r.period), r.due_date, r.source_url) for r in rows)


def get_month(db, business: Business, period: Period, create: bool = False, now=None) -> Optional[Month]:
    month = db.execute(select(Month).where(Month.business_id == business.id, Month.period == str(period))).scalars().first()
    if month is None and create:
        month = Month(business_id=business.id, period=str(period), is_demo=business.is_demo, updated_at=now)
        db.add(month)
        db.flush()
    return month


def return_statuses(rules: RulesConfig, business: Business, period: Period, month: Optional[Month], today: date,
                    ovs: Tuple[DueDateOverride, ...]) -> List[Dict[str, Any]]:
    out = []
    for rtype in (ReturnType.GSTR1, ReturnType.GSTR3B):
        filed = getattr(month, f"{rtype.value.lower()}_filed_on", None) if month else None
        nil = bool(getattr(month, f"{rtype.value.lower()}_is_nil", False)) if month else False
        findings = check_return_status(rules, rtype, period, filed, today, is_nil=nil,
                                       turnover_band=TurnoverBand(business.turnover_band), overrides=ovs)
        status = findings[0]
        bar = next((f for f in findings if f.code == "C6_TIME_BAR"), None)
        out.append({
            "return_type": rtype.value, "light": status.light.value, "is_nil": nil, **status.facts,
            "text": return_line(status.facts),
            "time_bar": bar.facts | {"light": bar.light.value} if bar else None,
        })
    return out


def latest_run(db, month: Optional[Month]) -> Optional[CheckRun]:
    if month is None:
        return None
    return db.execute(select(CheckRun).where(CheckRun.month_id == month.id).order_by(CheckRun.id.desc())).scalars().first()


def board(db, rules: RulesConfig, business: Business, today: date) -> List[Dict[str, Any]]:
    ovs = overrides(db)
    months = {m.period: m for m in db.execute(select(Month).where(Month.business_id == business.id)).scalars()}
    periods = set(months)
    if not business.is_demo:
        p, first = current_due_period(today), Period.parse(business.first_period)
        for _ in range(BOARD_MONTHS):
            if p < first:
                break
            periods.add(str(p))
            p = Period(p.year - 1, 12) if p.month == 1 else Period(p.year, p.month - 1)
    rows = []
    for period_s in sorted(periods, reverse=True):
        period = Period.parse(period_s)
        month = months.get(period_s)
        statuses = return_statuses(rules, business, period, month, today, ovs)
        run = latest_run(db, month)
        lights = [Light(s["light"]) for s in statuses] + ([Light(run.overall)] if run else [])
        rows.append({
            "period": period_s, "label": period_label(period), "is_demo": bool(month and month.is_demo),
            "light": worst(lights).value, "returns": statuses,
            "last_check": {"overall": run.overall, "run_at": run.run_at.isoformat() + "Z"} if run else None,
        })
    return rows


def _seal(cipher: FileCipher, value: Optional[dict]) -> Optional[dict]:
    if value is None:
        return None
    return {"enc": cipher.encrypt(json.dumps(value, ensure_ascii=False).encode("utf-8")).decode("ascii")}


def _open(cipher: FileCipher, stored: Optional[dict]) -> Optional[dict]:
    if stored is None:
        return None
    if set(stored) == {"enc"}:
        return json.loads(cipher.decrypt(stored["enc"].encode("ascii")))
    return stored  # legacy plaintext row (encrypted by encrypt_legacy_figures at startup)


def read_figures(month: Optional[Month], cipher: FileCipher) -> Tuple[Optional[dict], Optional[dict]]:
    """Typed GSTR-3B / GSTR-1 figures, decrypted. Stored Fernet-encrypted like uploads (DECISIONS D58)."""
    if month is None:
        return None, None
    return _open(cipher, month.gstr3b_figures), _open(cipher, month.gstr1_figures)


def write_figures(month: Month, cipher: FileCipher, gstr3b: Optional[dict], gstr1: Optional[dict]) -> None:
    month.gstr3b_figures, month.gstr1_figures = _seal(cipher, gstr3b), _seal(cipher, gstr1)


def encrypt_legacy_figures(db, cipher: FileCipher) -> int:
    """One-off, idempotent: encrypt figures saved before encryption existed. Returns rows changed."""
    changed = 0
    for month in db.execute(select(Month)).scalars():
        for attr in ("gstr3b_figures", "gstr1_figures"):
            value = getattr(month, attr)
            if value is not None and set(value) != {"enc"}:
                setattr(month, attr, _seal(cipher, value))
                changed += 1
    db.commit()
    return changed


def parse_figures(gstr3b: Optional[dict], gstr1: Optional[dict]):
    try:
        f3b = parse_gstr3b_manual(gstr3b) if gstr3b else None
        f1 = parse_gstr1_manual(gstr1) if gstr1 else None
    except ManualEntryError as exc:
        raise ValueError(str(exc)) from exc
    return f3b, f1


def run_month_checks(db, rules: RulesConfig, cipher: FileCipher, business: Business, month: Month, today: date, now,
                     explain_fn=None):
    sales = purchases = gstr2b = None
    for upload in uploads_for_month(db, month.id):
        if upload.status != "ready":
            continue
        parsed = load_documents(cipher, upload)
        if upload.kind == "gstr2b":
            gstr2b = parsed.gstr2b
        elif upload.kind == "purchase_register":
            purchases = parsed.register.documents
        else:
            sales = parsed.register.documents
    f3b, f1 = parse_figures(*read_figures(month, cipher))
    inputs = MonthInputs(
        period=Period.parse(month.period), sales=sales, purchases=purchases, gstr2b=gstr2b, gstr1=f1, gstr3b=f3b,
        gstr1_filed_on=month.gstr1_filed_on, gstr3b_filed_on=month.gstr3b_filed_on,
        gstr1_is_nil=month.gstr1_is_nil, gstr3b_is_nil=month.gstr3b_is_nil, overrides=overrides(db),
    )
    report = run_checks(rules, BusinessProfile(business.name, business.gstin, TurnoverBand(business.turnover_band)), inputs, today)
    data = report.to_dict()
    if explain_fn is not None:
        data["explanations"] = explain_fn(data)
    run = CheckRun(business_id=business.id, month_id=month.id, run_at=now, as_of=today, overall=report.overall.value,
                   rules_version=report.rules_version, report=data)
    db.add(run)
    db.flush()
    return run
