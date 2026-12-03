"""The shared demo account for showing Notice Shield to shop owners and CAs. Synthetic data only.

- User demo@demo.noticeshield.invalid with role "demo" (read-only for uploads, figures, settings, CA invites).
- Business "Sri Ganesh Stores (Demo)" with two months from the golden fixtures:
  October 2026 = the purchase-side golden month (red), September 2026 = the clean month (green, both filed).
- Refreshed (deleted and recreated) every time it runs, so visitors' clicks don't accumulate.

Runs at startup when GST_SEED_DEMO=1, or by hand:  python -m gst.services.seed_demo
Visitors sign in through /demo-login/<GST_DEMO_LOGIN_TOKEN>.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from sqlalchemy import select

from gst.db.models import Business, User
from gst.parsers.columns import propose_mapping
from gst.parsers.tables import read_table
from gst.rules import Period
from gst.services.months import get_month, run_month_checks, write_figures
from gst.services.uploads import confirm_mapping, store_upload
from gst.settings import GST_DIR

DEMO_EMAIL = "demo@demo.noticeshield.invalid"
GOLDEN = GST_DIR / "tests" / "golden"
MONTHS = {
    "2026-10-purchases": {"gstr1_filed_on": "2026-11-10", "gstr3b_filed_on": None},
    "2026-09-clean": {"gstr1_filed_on": "2026-10-10", "gstr3b_filed_on": "2026-10-19"},
}
MAX_BYTES = 5 * 1024 * 1024


def _load_month(db, cipher, business: Business, folder: Path, filed: dict, now):
    spec = json.loads((folder / "inputs.json").read_text(encoding="utf-8"))
    month = get_month(db, business, Period.parse(spec["period"]), create=True, now=now)
    month.gstr1_filed_on = date.fromisoformat(filed["gstr1_filed_on"]) if filed["gstr1_filed_on"] else None
    month.gstr3b_filed_on = date.fromisoformat(filed["gstr3b_filed_on"]) if filed["gstr3b_filed_on"] else None
    write_figures(month, cipher, spec.get("gstr3b_manual"), spec.get("gstr1_manual"))
    for kind, key in (("purchase_register", "purchase_register"), ("sales_register", "sales_register")):
        if spec.get(key):
            content = (folder / spec[key]).read_bytes()
            up = store_upload(db, cipher, business_id=business.id, month=month, kind=kind, filename=spec[key],
                              content=content, now=now, allow_test_2b=True, max_bytes=MAX_BYTES, remember_mapping=False)
            proposal = propose_mapping(read_table(up.filename, content).rows, "purchase" if kind == "purchase_register" else "sales")
            confirm_mapping(db, cipher, up, proposal.mapping, now, remember=False)
    if spec.get("gstr2b"):
        store_upload(db, cipher, business_id=business.id, month=month, kind="gstr2b", filename=spec["gstr2b"],
                     content=(folder / spec["gstr2b"]).read_bytes(), now=now, allow_test_2b=True, max_bytes=MAX_BYTES)
    return month


def seed_demo_account(db, rules, cipher, today, now, explain_fn=None) -> User:
    user = db.execute(select(User).where(User.email == DEMO_EMAIL)).scalars().first()
    if user is None:
        user = User(email=DEMO_EMAIL, role="demo", locale="en", created_at=now)
        db.add(user)
        db.flush()
    user.role = "demo"
    for old in db.execute(select(Business).where(Business.owner_user_id == user.id)).scalars():
        db.delete(old)
    db.flush()
    business = Business(owner_user_id=user.id, is_demo=False, name="Sri Ganesh Stores (Demo)", gstin="29AAAAA0001A1ZX",
                        state_code="29", business_type="retail", turnover_band="upto_1_5cr", filing_frequency="monthly",
                        ca_name="Demo CA", first_period="2026-09", created_at=now)
    db.add(business)
    db.flush()
    for folder, filed in MONTHS.items():
        month = _load_month(db, cipher, business, GOLDEN / folder, filed, now)
        run_month_checks(db, rules, cipher, business, month, today, now, explain_fn=explain_fn)
    db.commit()
    return user


def _main() -> int:  # pragma: no cover - thin CLI
    from gst.clock import Clock
    from gst.db.session import make_engine, make_session_factory
    from gst.rules import default_rules
    from gst.security.crypto import FileCipher
    from gst.settings import load_settings

    s = load_settings()
    clock = Clock()
    with make_session_factory(make_engine(s.database_url))() as db:
        seed_demo_account(db, default_rules(), FileCipher(s.fernet_key), clock.today_ist(), clock.now_utc())
    print(f"Demo account ready: {DEMO_EMAIL}. Sign-in link: {s.public_base_url}/demo-login/<GST_DEMO_LOGIN_TOKEN>")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
