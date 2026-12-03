"""'Try with demo data': a separate demo shop per user, loaded from the purchase-side golden month.

The golden month is the single source of truth, so the demo always shows exactly what the tests verify
(apart from filing status, which is computed for today's date).
"""
from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select

from gst.db.models import Business, User
from gst.model.gstin import state_code
from gst.parsers.columns import propose_mapping
from gst.parsers.tables import read_table
from gst.rules import Period
from gst.security.crypto import FileCipher
from gst.services.months import get_month, run_month_checks, write_figures
from gst.services.uploads import store_upload
from gst.settings import GST_DIR

DEMO_DIR = GST_DIR / "tests" / "golden" / "2026-10-purchases"


def demo_business(db, user: User):
    return db.execute(select(Business).where(Business.owner_user_id == user.id, Business.is_demo.is_(True))).scalars().first()


def load_demo(db, rules, cipher: FileCipher, user: User, today, now, max_bytes: int, explain_fn=None):
    spec = json.loads((DEMO_DIR / "inputs.json").read_text(encoding="utf-8"))
    old = demo_business(db, user)
    if old is not None:
        db.delete(old)
        db.flush()
    b = spec["business"]
    business = Business(
        owner_user_id=user.id, is_demo=True, name=b["name"], gstin=b["gstin"], state_code=state_code(b["gstin"]),
        business_type="retail", turnover_band=b["turnover_band"], filing_frequency="monthly",
        first_period=spec["period"], created_at=now,
    )
    db.add(business)
    db.flush()
    month = get_month(db, business, Period.parse(spec["period"]), create=True, now=now)
    month.gstr1_filed_on = _date(spec.get("gstr1_filed_on"))
    month.gstr3b_filed_on = _date(spec.get("gstr3b_filed_on"))
    write_figures(month, cipher, spec.get("gstr3b_manual"), spec.get("gstr1_manual"))

    purchases = (DEMO_DIR / spec["purchase_register"]).read_bytes()
    up = store_upload(db, cipher, business_id=business.id, month=month, kind="purchase_register",
                      filename=spec["purchase_register"], content=purchases, now=now, allow_test_2b=True,
                      max_bytes=max_bytes, remember_mapping=False)
    proposal = propose_mapping(read_table(up.filename, purchases).rows, "purchase")
    from gst.services.uploads import confirm_mapping

    confirm_mapping(db, cipher, up, proposal.mapping, now, remember=False)
    store_upload(db, cipher, business_id=business.id, month=month, kind="gstr2b", filename=spec["gstr2b"],
                 content=(DEMO_DIR / spec["gstr2b"]).read_bytes(), now=now, allow_test_2b=True, max_bytes=max_bytes)
    run = run_month_checks(db, rules, cipher, business, month, today, now, explain_fn=explain_fn)
    return business, month, run


def _date(value):
    from datetime import date

    return date.fromisoformat(value) if value else None
