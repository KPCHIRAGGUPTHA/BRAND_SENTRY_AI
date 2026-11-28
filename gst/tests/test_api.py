"""API tests: sign-in, onboarding, scoping, encrypted uploads, mapping, figures, checks, demo, reminders."""
import json
from datetime import datetime

import pytest
from sqlalchemy import select

from gst.db.models import AuditLog, Event, Notification, Reminder, Upload
from gst.tests.api_helpers import GOLDEN, SHOP, last_code, login, make_client, onboard, upload
from gst.tests.test_golden_months import build_report

PURCHASES = GOLDEN / "2026-10-purchases"


@pytest.fixture
def client():
    return make_client()


def db(client):
    return client.app_ref.state.session_factory()


# --- sign-in ---------------------------------------------------------------------

def test_otp_sign_in_creates_user_and_session(client):
    me = login(client)
    assert me == {"email": "owner@example.test", "locale": "en", "business": None, "has_demo": False, "ca_clients": 0}
    assert client.get("/api/v1/me").json()["email"] == "owner@example.test"
    msg = client.email.sent[-1]
    assert "10 minutes" in msg.body and msg.to == ("owner@example.test",)
    with db(client) as s:
        assert [e.name for e in s.execute(select(Event)).scalars()] == ["signup"]


def test_code_is_six_digits_and_stored_hashed(client):
    client.post("/api/v1/auth/otp/request", json={"email": "a@example.test"})
    code = last_code(client, "a@example.test")
    assert len(code) == 6 and code.isdigit()
    from gst.db.models import LoginCode

    with db(client) as s:
        row = s.execute(select(LoginCode)).scalars().one()
        assert code not in row.code_hash and len(row.code_hash) == 64


def test_wrong_code_counts_attempts_then_locks(client):
    client.post("/api/v1/auth/otp/request", json={"email": "a@example.test"})
    good = last_code(client, "a@example.test")
    bad = "000000" if good != "000000" else "111111"
    lefts = [client.post("/api/v1/auth/otp/verify", json={"email": "a@example.test", "code": bad}).json() for _ in range(5)]
    assert [l["attempts_left"] for l in lefts] == [4, 3, 2, 1, 0]
    r = client.post("/api/v1/auth/otp/verify", json={"email": "a@example.test", "code": good})
    assert r.status_code == 400 and r.json()["detail"] == "code_expired"  # locked after 5 tries


def test_code_expires_after_ten_minutes(client):
    client.post("/api/v1/auth/otp/request", json={"email": "a@example.test"})
    code = last_code(client, "a@example.test")
    client.clock.advance(minutes=10, seconds=1)
    r = client.post("/api/v1/auth/otp/verify", json={"email": "a@example.test", "code": code})
    assert r.json()["detail"] == "code_expired"


def test_new_request_cancels_old_code(client):
    client.post("/api/v1/auth/otp/request", json={"email": "a@example.test"})
    old = last_code(client, "a@example.test")
    client.post("/api/v1/auth/otp/request", json={"email": "a@example.test"})
    new = last_code(client, "a@example.test")
    if old != new:
        assert client.post("/api/v1/auth/otp/verify", json={"email": "a@example.test", "code": old}).status_code == 400
    assert client.post("/api/v1/auth/otp/verify", json={"email": "a@example.test", "code": new}).status_code == 200


def test_rate_limit_per_email_and_window_resets(client):
    for _ in range(5):
        assert client.post("/api/v1/auth/otp/request", json={"email": "a@example.test"}).status_code == 200
    r = client.post("/api/v1/auth/otp/request", json={"email": "a@example.test"})
    assert r.status_code == 429 and r.json()["scope"] == "email"
    assert client.post("/api/v1/auth/otp/request", json={"email": "b@example.test"}).status_code == 200
    client.clock.advance(hours=1, seconds=1)
    assert client.post("/api/v1/auth/otp/request", json={"email": "a@example.test"}).status_code == 200


def test_rate_limit_per_ip():
    c = make_client(otp_requests_per_ip_per_hour=3)
    for i in range(3):
        assert c.post("/api/v1/auth/otp/request", json={"email": f"u{i}@example.test"}).status_code == 200
    r = c.post("/api/v1/auth/otp/request", json={"email": "u9@example.test"})
    assert r.status_code == 429 and r.json()["scope"] == "ip"


def test_verify_rate_limit_per_ip():
    c = make_client(otp_verifies_per_ip_per_hour=2)
    for _ in range(2):
        c.post("/api/v1/auth/otp/verify", json={"email": "x@example.test", "code": "123456"})
    assert c.post("/api/v1/auth/otp/verify", json={"email": "x@example.test", "code": "123456"}).status_code == 429


def test_invalid_email_and_unauthenticated(client):
    assert client.post("/api/v1/auth/otp/request", json={"email": "not-an-email"}).status_code == 422
    assert client.get("/api/v1/me").status_code == 401
    assert client.get("/api/v1/months").status_code == 401


def test_logout_revokes_session(client):
    login(client)
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/me").status_code == 401


def test_session_cookie_is_httponly_and_lax(client):
    client.post("/api/v1/auth/otp/request", json={"email": "a@example.test"})
    r = client.post("/api/v1/auth/otp/verify", json={"email": "a@example.test", "code": last_code(client, "a@example.test")})
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie


# --- onboarding -------------------------------------------------------------------

def test_onboarding_derives_state_and_first_period(client):
    login(client)
    assert client.get("/api/v1/months").json()["detail"] == "onboarding_required"
    b = onboard(client)
    assert b["state"] == "Karnataka" and b["first_period"] == "2026-10" and b["filing_frequency"] == "monthly"
    assert client.post("/api/v1/business", json=SHOP).status_code == 409


@pytest.mark.parametrize("change, detail", [
    ({"gstin": "29AAAAA0001A1ZY"}, "invalid_gstin"),
    ({"filing_frequency": "quarterly"}, "frequency_not_supported"),
    ({"business_type": "bank"}, "invalid_business_type"),
    ({"turnover_band": "huge"}, "invalid_turnover_band"),
    ({"ca_email": "nope"}, "invalid_ca_email"),
])
def test_onboarding_validation(client, change, detail):
    login(client)
    r = client.post("/api/v1/business", json={**SHOP, **change})
    assert r.status_code == 422 and r.json()["detail"] == detail


def test_gstin_live_check_and_waitlist(client):
    assert client.get("/api/v1/gstin/check", params={"gstin": "27aapfu0939f1zv"}).json() == {
        "gstin": "27AAPFU0939F1ZV", "valid": True, "state_code": "27", "state": "Maharashtra"}
    assert client.get("/api/v1/gstin/check", params={"gstin": "27AAPFU0939F1ZW"}).json()["valid"] is False
    assert client.post("/api/v1/waitlist", json={"email": "q@example.test", "reason": "quarterly"}).json() == {"joined": True}


# --- board, filing, figures ----------------------------------------------------------

def test_board_starts_with_the_month_due_now(client):
    login(client); onboard(client)
    months = client.get("/api/v1/months").json()["months"]
    assert [m["period"] for m in months] == ["2026-10"]
    gstr1, gstr3b = months[0]["returns"]
    assert (gstr1["state"], gstr1["days_late"], gstr1["late_fee_paise"]) == ("OVERDUE", 4, 20000)
    assert (gstr3b["state"], gstr3b["days_left"]) == ("DUE_SOON", 5)
    assert months[0]["light"] == "red"


def test_mark_filed_and_validation(client):
    login(client); onboard(client)
    r = client.patch("/api/v1/months/2026-10/returns/gstr1", json={"filed": True, "filed_on": "2026-11-10"})
    assert r.json()["returns"][0]["state"] == "FILED"
    assert client.patch("/api/v1/months/2026-10/returns/gstr1", json={"filed": True, "filed_on": "2026-12-01"}).json()["detail"] == "filed_date_in_future"
    assert client.patch("/api/v1/months/2026-10/returns/gstr1", json={"filed": True, "filed_on": "2026-10-31"}).json()["detail"] == "filed_before_period_ended"
    assert client.patch("/api/v1/months/2026-10/returns/gstr9", json={"filed": True}).json()["detail"] == "invalid_return_type"
    r = client.patch("/api/v1/months/2026-10/returns/gstr1", json={"filed": False})
    assert r.json()["returns"][0]["filed_on"] is None


def test_figures_validated_and_saved(client):
    login(client); onboard(client)
    bad = client.put("/api/v1/months/2026-10/figures", json={"gstr3b": {"3.1a": {"vat": "1"}}})
    assert bad.status_code == 422
    good = {"3.1a": {"cgst": "6,300", "sgst": "6300"}}
    assert client.put("/api/v1/months/2026-10/figures", json={"gstr3b": good}).json()["figures"]["gstr3b"] == good
    assert client.get("/api/v1/months/2026-10").json()["figures"]["gstr3b"] == good


def test_future_and_bad_periods(client):
    login(client); onboard(client)
    assert client.get("/api/v1/months/2027-05").json()["detail"] == "future_period"
    assert client.get("/api/v1/months/2026-13").json()["detail"] == "invalid_period"


# --- uploads ---------------------------------------------------------------------------

def test_upload_is_encrypted_at_rest(client):
    login(client); onboard(client)
    r = upload(client, "2026-10", "purchase_register", PURCHASES / "purchases.csv")
    assert r.status_code == 200, r.text
    raw = (PURCHASES / "purchases.csv").read_bytes()
    with db(client) as s:
        row = s.execute(select(Upload)).scalars().one()
        assert raw not in row.content_encrypted and b"Sri Lakshmi" not in row.content_encrypted
        assert client.app_ref.state.cipher.decrypt(row.content_encrypted) == raw


def test_first_upload_needs_mapping_then_is_remembered(client):
    login(client); onboard(client)
    first = upload(client, "2026-10", "purchase_register", PURCHASES / "purchases.csv").json()
    assert first["status"] == "needs_mapping"
    proposal = first["proposal"]
    assert proposal["headers"][proposal["mapping"]["doc_number"]] == "Supplier Invoice No."
    assert len(proposal["sample_rows"]) == 3 and proposal["missing_required"] == []
    assert client.post("/api/v1/months/2026-10/check").json()["detail"] == "uploads_need_mapping"
    done = client.post(f"/api/v1/uploads/{first['id']}/mapping", json={"mapping": proposal["mapping"]}).json()
    assert done["status"] == "ready" and done["summary"]["documents"] == 14 and done["summary"]["error_count"] == 0
    # Same export next time: mapped automatically.
    again = upload(client, "2026-09", "purchase_register", PURCHASES / "purchases.csv").json()
    assert again["status"] == "ready"


def test_bad_mapping_is_rejected_with_problems(client):
    login(client); onboard(client)
    up = upload(client, "2026-10", "purchase_register", PURCHASES / "purchases.csv").json()
    r = client.post(f"/api/v1/uploads/{up['id']}/mapping", json={"mapping": {"doc_number": 4, "doc_date": 4}})
    assert r.status_code == 422 and r.json()["detail"] == "invalid_mapping" and r.json()["problems"]


def test_new_upload_replaces_old_of_same_kind(client):
    login(client); onboard(client)
    upload(client, "2026-10", "purchase_register", PURCHASES / "purchases.csv")
    upload(client, "2026-10", "purchase_register", PURCHASES / "purchases.csv")
    assert len(client.get("/api/v1/months/2026-10").json()["uploads"]) == 1


@pytest.mark.parametrize("kind, content, name, status, detail", [
    ("purchase_register", b"", "a.csv", 422, "empty_file"),
    ("purchase_register", b"x" * (5 * 1024 * 1024 + 1), "a.csv", 413, "file_too_large"),
    ("purchase_register", b"hello", "a.pdf", 422, "file_unreadable"),
    ("purchase_register", b"a,b\n1,2\n", "a.csv", 422, "file_unreadable"),
    ("invoices", b"a", "a.csv", 422, "unknown_kind"),
    ("gstr2b", b"{not json", "2b.json", 422, "gstr2b_unreadable"),
])
def test_upload_errors(client, kind, content, name, status, detail):
    login(client); onboard(client)
    r = upload(client, "2026-10", kind, content, filename=name)
    assert r.status_code == status and r.json()["detail"] == detail


def test_gstr2b_upload_is_coming_soon_without_test_flag():
    c = make_client(allow_test_2b=False)
    login(c); onboard(c)
    r = upload(c, "2026-10", "gstr2b", PURCHASES / "gstr2b.json")
    assert r.json()["detail"] == "gstr2b_coming_soon"


def test_users_cannot_see_each_others_uploads(client):
    login(client, "a@example.test"); onboard(client)
    up = upload(client, "2026-10", "purchase_register", PURCHASES / "purchases.csv").json()
    client.post("/api/v1/auth/logout")
    login(client, "b@example.test"); onboard(client, gstin="27AAPFU0939F1ZV")
    assert client.get(f"/api/v1/uploads/{up['id']}").status_code == 404
    assert client.post(f"/api/v1/uploads/{up['id']}/mapping", json={"mapping": {}}).status_code == 404
    assert client.delete(f"/api/v1/uploads/{up['id']}").status_code == 404
    assert client.get("/api/v1/months/2026-10").json()["uploads"] == []


# --- checks ------------------------------------------------------------------------------

def _load_purchase_golden(client, period="2026-10"):
    spec = json.loads((PURCHASES / "inputs.json").read_text(encoding="utf-8"))
    up = upload(client, period, "purchase_register", PURCHASES / "purchases.csv").json()
    client.post(f"/api/v1/uploads/{up['id']}/mapping", json={"mapping": up["proposal"]["mapping"]})
    upload(client, period, "gstr2b", PURCHASES / "gstr2b.json")
    client.put(f"/api/v1/months/{period}/figures", json={"gstr3b": spec["gstr3b_manual"], "gstr1": spec["gstr1_manual"]})
    client.patch(f"/api/v1/months/{period}/returns/gstr1", json={"filed": True, "filed_on": spec["gstr1_filed_on"]})


def test_check_via_api_equals_the_golden_engine_report(client):
    """Same inputs through upload -> mapping -> figures -> check give exactly the golden report."""
    login(client); onboard(client)
    _load_purchase_golden(client)
    report = client.post("/api/v1/months/2026-10/check").json()
    expected = json.loads(json.dumps(build_report("2026-10-purchases").to_dict(), ensure_ascii=False))
    for key in ("run_id", "run_at", "disclaimer", "llm_used", "summary"):
        report.pop(key)
    for f in report["findings"]:
        assert f.pop("text") and "explanation" in f
        f.pop("explanation")
    for n in report["not_checked"]:
        assert n.pop("text")
    assert report == expected  # clock fixed at the golden as_of (15-11-2026)
    assert client.get("/api/v1/months/2026-10/report").json()["overall"] == "red"
    assert client.get("/api/v1/months").json()["months"][0]["last_check"]["overall"] == "red"


def test_report_carries_disclaimer_and_no_llm(client):
    login(client); onboard(client)
    r = client.post("/api/v1/months/2026-10/check").json()
    assert r["disclaimer"] == "Estimates to help you and your CA. Not tax advice." and r["llm_used"] is False
    assert r["overall"] == "red"  # GSTR-1 overdue, and nothing uploaded
    assert {n["id"] for n in r["not_checked"]} >= {"C1", "C2", "C3", "C4", "ITC_IMPORTS", "ITC_ISD"}


def test_no_report_yet(client):
    login(client); onboard(client)
    assert client.get("/api/v1/months/2026-10/report").status_code == 404


# --- demo ----------------------------------------------------------------------------------

def test_demo_loads_separately_and_matches_golden(client):
    login(client); onboard(client)
    r = client.post("/api/v1/demo").json()
    assert r["period"] == "2026-10" and r["report"]["overall"] == "red"
    expected = json.loads(json.dumps(build_report("2026-10-purchases").to_dict(), ensure_ascii=False))
    assert [f["code"] for f in r["report"]["findings"]] == [f["code"] for f in expected["findings"]]
    # Real shop untouched; demo shop reachable with ?demo=1
    assert client.get("/api/v1/months/2026-10").json()["uploads"] == []
    demo = client.get("/api/v1/months?demo=1").json()
    assert demo["business"]["is_demo"] and [m["period"] for m in demo["months"]] == ["2026-10"]
    assert client.get("/api/v1/me").json()["has_demo"] is True
    # Reloading replaces it; removing deletes it.
    client.post("/api/v1/demo")
    assert client.delete("/api/v1/demo").json() == {"removed": True}
    assert client.get("/api/v1/months?demo=1").status_code == 404


def test_demo_works_before_onboarding(client):
    login(client)
    assert client.post("/api/v1/demo").status_code == 200


def test_demo_mapping_is_not_remembered_for_real_uploads(client):
    login(client); onboard(client)
    client.post("/api/v1/demo")
    assert upload(client, "2026-10", "purchase_register", PURCHASES / "purchases.csv").json()["status"] == "needs_mapping"


# --- reminders -----------------------------------------------------------------------------

def test_reminders_endpoint_needs_secret(client):
    assert client.post("/api/v1/internal/reminders/run").status_code == 403
    assert client.post("/api/v1/internal/reminders/run", headers={"x-internal-secret": "nope"}).status_code == 403
    c = make_client(internal_secret="")
    assert c.post("/api/v1/internal/reminders/run", headers={"x-internal-secret": ""}).status_code == 404


def run_cron(client):
    r = client.post("/api/v1/internal/reminders/run", headers={"x-internal-secret": "cron-secret"})
    assert r.status_code == 200
    return r.json()


def test_reminders_before_and_after_due_with_ca_copy(client):
    login(client); onboard(client)
    client.post("/api/v1/demo")          # demo shops never get reminders
    client.email.sent.clear()
    # 15-11 IST: GSTR-1 (due 11-11) is 4 days late -> latest slot T+3; GSTR-3B (due 20-11) T-5.
    assert run_cron(client)["reminders_sent"] == 2
    by_subject = {m.subject: m for m in client.email.sent}
    late = by_subject["GSTR-1 for October 2026 is overdue by 4 day(s)"]
    assert late.cc == ("ca@example.test",) and "Estimated late fee so far: ₹200." in late.body
    soon = by_subject["GSTR-3B for October 2026 is due on 20-11-2026"]
    assert soon.cc == ()
    # Idempotent on the same day.
    assert run_cron(client)["reminders_sent"] == 0
    # Marking filed stops that return's reminders.
    client.patch("/api/v1/months/2026-10/returns/gstr1", json={"filed": True, "filed_on": "2026-11-15"})
    client.clock.advance(days=3)        # 18-11: T-2 for 3B only
    assert run_cron(client)["reminders_sent"] == 1
    with db(client) as s:
        assert s.execute(select(Notification)).scalars().all()  # in-app copies too
        channels = {r.channel for r in s.execute(select(Reminder)).scalars()}
        assert channels == {"email", "in_app"}


def test_audit_log_records_access(client):
    login(client); onboard(client)
    up = upload(client, "2026-10", "purchase_register", PURCHASES / "purchases.csv").json()
    client.post(f"/api/v1/uploads/{up['id']}/mapping", json={"mapping": up["proposal"]["mapping"]})
    client.post("/api/v1/months/2026-10/check")
    client.get("/api/v1/months/2026-10/report")
    with db(client) as s:
        actions = [a.action for a in s.execute(select(AuditLog).order_by(AuditLog.id)).scalars()]
    assert actions == ["login", "business_create", "upload", "mapping_confirm", "check_run", "report_view"]


def test_events_recorded(client):
    login(client); onboard(client)
    client.post("/api/v1/demo")
    client.post("/api/v1/months/2026-10/check")
    client.get("/api/v1/months/2026-10/report")
    with db(client) as s:
        names = [e.name for e in s.execute(select(Event).order_by(Event.id)).scalars()]
    assert names == ["signup", "onboarded", "demo_loaded", "check_run", "report_viewed"]
