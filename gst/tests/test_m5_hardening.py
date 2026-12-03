"""M5 hardening: CSRF, security headers, body limits, rate limits, encrypted figures, delete-my-data,
PII scrubbing for error monitoring, and the shared demo account."""
import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text

from gst.db.models import AuditLog, Month, User
from gst.monitoring import before_send, scrub_text
from gst.tests.api_helpers import GOLDEN, login, make_client, onboard, upload
from gst.tests.test_api import _load_purchase_golden

PURCHASES = GOLDEN / "2026-10-purchases"


def db(c):
    return c.app_ref.state.session_factory()


# --- CSRF ------------------------------------------------------------------------------------------------------

def test_state_changing_calls_need_the_csrf_header():
    c = make_client()
    login(c); onboard(c)
    bare = TestClient(c.app_ref, cookies=c.cookies)   # same session cookie, no custom header
    r = bare.put("/api/v1/months/2026-10/figures", json={"gstr3b": {"3.1a": {"cgst": "1"}}})
    assert r.status_code == 403 and r.json()["detail"] == "csrf_header_missing"
    assert bare.post("/api/v1/auth/otp/request", json={"email": "x@example.test"}).status_code == 403
    assert bare.get("/api/v1/months").status_code == 200                       # reads are fine
    assert c.put("/api/v1/months/2026-10/figures", json={"gstr3b": {"3.1a": {"cgst": "1"}}}).status_code == 200


def test_foreign_origin_is_rejected_even_with_the_header():
    c = make_client()
    login(c); onboard(c)
    r = c.patch("/api/v1/business", json={"name": "Hacked"}, headers={"Origin": "https://evil.example"})
    assert r.json()["detail"] == "bad_origin"
    assert c.patch("/api/v1/business", json={"name": "Fine Name"}, headers={"Origin": "http://localhost:5180"}).status_code == 200


def test_webhook_and_cron_are_exempt_from_csrf_but_still_protected():
    c = make_client()
    bare = TestClient(c.app_ref)
    assert bare.post("/api/v1/internal/reminders/run", headers={"x-internal-secret": "cron-secret"}).status_code == 200
    assert bare.post("/api/v1/webhooks/whatsapp", content=b"{}").status_code == 503   # no app secret configured


# --- headers & limits ----------------------------------------------------------------------------------------------

def test_security_headers():
    c = make_client()
    h = c.get("/api/v1/health").headers
    assert "frame-ancestors 'none'" in h["content-security-policy"] and "default-src 'self'" in h["content-security-policy"]
    assert h["x-frame-options"] == "DENY" and h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "no-referrer" and "camera=()" in h["permissions-policy"]
    assert "strict-transport-security" not in h                                 # HSTS only in production
    prod = make_client(env="production")
    assert prod.get("/api/v1/health").headers["strict-transport-security"].startswith("max-age=31536000")


def test_request_body_limits():
    c = make_client()
    login(c); onboard(c)
    big_json = {"gstr3b": {"3.1a": {"cgst": "1" * 300_000}}}
    assert c.put("/api/v1/months/2026-10/figures", json=big_json).status_code == 413
    r = upload(c, "2026-10", "purchase_register", b"x" * (6 * 1024 * 1024 + 10), "big.csv")
    assert r.status_code == 413


def test_upload_rate_limit():
    c = make_client()
    login(c); onboard(c)
    content = (PURCHASES / "purchases.csv").read_bytes()
    codes = [upload(c, "2026-10", "purchase_register", content, "p.csv").status_code for _ in range(31)]
    assert codes[:30] == [200] * 30 and codes[30] == 429
    c.clock.advance(hours=1, seconds=1)
    assert upload(c, "2026-10", "purchase_register", content, "p.csv").status_code == 200


def test_share_view_rate_limit_by_ip():
    c = make_client()
    for _ in range(120):
        assert c.get("/api/v1/share/nope").status_code == 404
    assert c.get("/api/v1/share/nope").status_code == 429


def test_session_cookie_is_secure_in_production():
    c = make_client(cookie_secure=True)
    c.post("/api/v1/auth/otp/request", json={"email": "a@example.test"})
    from gst.tests.api_helpers import last_code
    r = c.post("/api/v1/auth/otp/verify", json={"email": "a@example.test", "code": last_code(c, "a@example.test")})
    cookie = r.headers["set-cookie"].lower()
    assert "secure" in cookie and "httponly" in cookie and "samesite=lax" in cookie


# --- encrypted typed figures -------------------------------------------------------------------------------------

def test_typed_figures_are_encrypted_at_rest():
    c = make_client()
    login(c); onboard(c)
    figures = {"3.1a": {"cgst": "6,300.00", "sgst": "6300"}}
    c.put("/api/v1/months/2026-10/figures", json={"gstr3b": figures, "gstr1": {"outward_liability": {"cgst": "6,300"}}})
    with db(c) as s:
        raw = s.execute(text("select gstr3b_figures, gstr1_figures from months")).one()
        assert "6,300" not in str(raw) and "6300" not in str(raw) and '"enc"' in str(raw[0])
    assert c.get("/api/v1/months/2026-10").json()["figures"]["gstr3b"] == figures


def test_legacy_plaintext_figures_are_encrypted_at_startup():
    from gst.services.months import encrypt_legacy_figures, read_figures

    c = make_client()
    login(c); onboard(c)
    c.put("/api/v1/months/2026-10/figures", json={"gstr3b": {"3.1a": {"cgst": "1"}}})
    with db(c) as s:
        m = s.execute(select(Month)).scalars().one()
        m.gstr3b_figures = {"3.1a": {"cgst": "99"}}       # simulate a row from before M5
        s.commit()
        cipher = c.app_ref.state.cipher
        assert encrypt_legacy_figures(s, cipher) == 1 and encrypt_legacy_figures(s, cipher) == 0
        m = s.execute(select(Month)).scalars().one()
        assert set(m.gstr3b_figures) == {"enc"} and read_figures(m, cipher)[0] == {"3.1a": {"cgst": "99"}}


# --- delete my data ------------------------------------------------------------------------------------------------

def _everything(c) -> str:
    """Every row of every table as text, to search for anything identifying."""
    out = []
    with db(c) as s:
        for table in inspect(s.get_bind()).get_table_names():
            for row in s.execute(text(f"select * from {table}")):
                out.append(f"{table}: {tuple(row)}")
    return "\n".join(out)


def test_delete_my_data_removes_everything_and_keeps_one_anonymous_audit_entry():
    c = make_client(wa_app_secret="s")
    login(c, "owner@example.test"); onboard(c)
    _load_purchase_golden(c)
    c.post("/api/v1/months/2026-10/check")
    c.post("/api/v1/months/2026-10/share", json={})
    c.post("/api/v1/demo")
    c.put("/api/v1/me/whatsapp", json={"phone": "9800000001", "opt_in": True, "consent": True})
    c.post("/api/v1/months/2026-10/check")            # report_ready -> WhatsApp message log (dry-run)
    token = c.post("/api/v1/ca/invite", json={}).json()["url"].rsplit("/", 1)[1]
    c.post("/api/v1/waitlist", json={"email": "owner@example.test", "reason": "quarterly"})
    before = _everything(c)
    assert "owner@example.test" in before and "29AAAAA0001A1ZX" in before and "919800000001" in before

    assert c.request("DELETE", "/api/v1/me", json={"confirm": "nope"}).status_code == 422
    r = c.request("DELETE", "/api/v1/me", json={"confirm": "DELETE"})
    assert r.status_code == 200 and r.json()["deleted"] is True
    after = _everything(c)
    for secret in ("owner@example.test", "29AAAAA0001A1ZX", "919800000001", "Sri Ganesh Stores", "ca@example.test",
                   "Sri Lakshmi Traders", "Mumbai Packaging"):
        assert secret not in after, (secret, [line for line in after.splitlines() if secret in line][:3])
    for table in ("businesses", "months", "uploads", "check_runs", "share_links", "ca_links", "column_mappings",
                  "whatsapp_messages", "sessions", "login_codes", "events", "reminders", "notifications"):
        with db(c) as s:
            assert s.execute(text(f"select count(*) from {table}")).scalar_one() == 0, table
    with db(c) as s:
        audit = s.execute(select(AuditLog)).scalars().all()
        assert [(a.action, a.user_id, a.business_id, a.ip, a.target) for a in audit] == [("account_deleted", None, None, "", "")]
    assert c.get("/api/v1/me").status_code == 401
    assert c.post(f"/api/v1/ca/accept/{token}").status_code == 401


def test_deleting_a_ca_removes_only_their_access():
    c = make_client()
    login(c, "owner@example.test"); onboard(c)
    token = c.post("/api/v1/ca/invite", json={}).json()["url"].rsplit("/", 1)[1]
    c.post("/api/v1/auth/logout")
    login(c, "ca@example.test")
    c.post(f"/api/v1/ca/accept/{token}")
    c.request("DELETE", "/api/v1/me", json={"confirm": "DELETE"})
    login(c, "owner@example.test")
    assert c.get("/api/v1/ca/link").json()["active"] is None
    assert c.get("/api/v1/months").status_code == 200        # owner's business untouched


# --- error monitoring --------------------------------------------------------------------------------------------

def test_scrubber_removes_identifiers():
    s = scrub_text("GSTIN 29AAAAA0001A1ZX for owner@example.test, call +91 98000 00001 or 9800000001; "
                   "GET /api/v1/share/abcDEF123_- and /ca/accept/tok and /demo-login/xyz")
    assert s == ("GSTIN [gstin] for [email], call [phone] or [phone]; "
                 "GET /api/v1/share/[token] and /ca/accept/[token] and /demo-login/[token]")


def test_before_send_strips_request_user_and_locals():
    event = {
        "request": {"method": "POST", "url": "https://x/api/v1/share/SECRET?x=1", "data": {"gstin": "29AAAAA0001A1ZX"},
                    "cookies": {"ns_session": "abc"}, "headers": {"Cookie": "ns_session=abc"}},
        "user": {"email": "a@b.in"}, "server_name": "host",
        "exception": {"values": [{"value": "bad GSTIN 29AAAAA0001A1ZX",
                                  "stacktrace": {"frames": [{"vars": {"email": "a@b.in"}, "function": "f"}]}}]},
        "breadcrumbs": {"values": [{"message": "sent to 9800000001"}]},
    }
    out = before_send(event)
    dumped = json.dumps(out)
    assert out["request"] == {"method": "POST", "url": "https://x/api/v1/share/[token]"}
    for leaked in ("29AAAAA0001A1ZX", "a@b.in", "9800000001", "ns_session", "SECRET", "vars", "server_name", "user"):
        assert leaked not in dumped


# --- demo account ------------------------------------------------------------------------------------------------

def demo_client():
    return make_client(seed_demo=True, demo_login_token="demo-token-123")


def test_demo_account_is_seeded_and_reachable_by_link():
    c = demo_client()
    assert c.get("/demo-login/wrong", follow_redirects=False).status_code == 404
    r = c.get("/demo-login/demo-token-123", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/#/board"
    months = {m["period"]: m for m in c.get("/api/v1/months").json()["months"]}
    assert months["2026-10"]["last_check"]["overall"] == "red"
    assert months["2026-09"]["last_check"]["overall"] == "green"
    assert c.get("/api/v1/business").json()["name"] == "Sri Ganesh Stores (Demo)"


def test_demo_account_is_read_only_for_data_and_settings():
    c = demo_client()
    c.get("/demo-login/demo-token-123")
    assert c.post("/api/v1/months/2026-10/check").status_code == 200              # allowed: try the flow
    assert c.post("/api/v1/months/2026-10/share", json={}).status_code == 200
    blocked = [
        upload(c, "2026-10", "purchase_register", (PURCHASES / "purchases.csv").read_bytes(), "p.csv"),
        c.put("/api/v1/months/2026-10/figures", json={"gstr3b": None}),
        c.patch("/api/v1/business", json={"name": "Mine now"}),
        c.post("/api/v1/ca/invite", json={"email": "x@example.test"}),
        c.put("/api/v1/me/whatsapp", json={"phone": "9800000001", "opt_in": True, "consent": True}),
        c.request("DELETE", "/api/v1/me", json={"confirm": "DELETE"}),
    ]
    assert [(r.status_code, r.json()["detail"]) for r in blocked] == [(403, "demo_read_only")] * 6


def test_demo_seed_is_idempotent_and_disabled_without_token():
    from gst.services.seed_demo import DEMO_EMAIL, seed_demo_account

    c = demo_client()
    with db(c) as s:
        st = c.app_ref.state
        seed_demo_account(s, st.rules, st.cipher, st.clock.today_ist(), st.clock.now_utc())
        assert s.execute(select(User).where(User.email == DEMO_EMAIL)).scalars().one().role == "demo"
        assert s.execute(text("select count(*) from businesses")).scalar_one() == 1
    assert make_client(seed_demo=True).get("/demo-login/anything", follow_redirects=False).status_code == 404



# --- email: Resend backend ----------------------------------------------------------------------------------------

def test_resend_backend_payload_and_failure():
    import httpx

    from gst.notify.email import EmailMessage, ResendEmailBackend, make_email_backend

    seen = []

    def handler(request):
        seen.append((str(request.url), request.headers["authorization"], json.loads(request.content)))
        return httpx.Response(200 if len(seen) == 1 else 422, json={"id": "e1"})

    b = ResendEmailBackend("re_key", "Notice Shield <no-reply@ns.example>", transport=httpx.MockTransport(handler))
    b.send(EmailMessage(to=("a@b.in",), cc=("ca@b.in",), subject="Code", body="123456"))
    url, auth, body = seen[0]
    assert url == "https://api.resend.com/emails" and auth == "Bearer re_key"
    assert body == {"from": "Notice Shield <no-reply@ns.example>", "to": ["a@b.in"], "cc": ["ca@b.in"],
                    "subject": "Code", "text": "123456"}
    with pytest.raises(RuntimeError, match="email_send_failed:422"):
        b.send(EmailMessage(to=("a@b.in",), subject="x", body="y"))
    with pytest.raises(ValueError):
        make_email_backend("resend", "", "")


def test_resend_requires_key_and_sender(monkeypatch):
    from gst.settings import ConfigError, load_settings

    monkeypatch.setenv("GST_EMAIL_BACKEND", "resend")
    monkeypatch.delenv("GST_RESEND_API_KEY", raising=False)
    monkeypatch.delenv("GST_EMAIL_FROM", raising=False)
    with pytest.raises(ConfigError, match="GST_RESEND_API_KEY"):
        load_settings()


def test_email_outage_gives_a_clear_error_not_a_crash():
    from gst.notify.email import EmailBackend

    class Down(EmailBackend):
        def send(self, message):
            raise RuntimeError("email_send_failed:500")

    c = make_client()
    c.app_ref.state.email_backend = Down()
    r = c.post("/api/v1/auth/otp/request", json={"email": "a@example.test"})
    assert r.status_code == 503 and r.json()["detail"] == "email_unavailable"
