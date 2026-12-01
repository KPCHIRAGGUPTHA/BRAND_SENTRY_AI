"""WhatsApp: templates, consent, dry-run vs live sending, email fallback, signed webhook, STOP/START."""
import copy
import hashlib
import hmac
import json
from datetime import datetime

import httpx
import pytest
from sqlalchemy import select

from gst.db.models import Reminder, User, WhatsAppInbound, WhatsAppMessage
from gst.notify.whatsapp import (
    PhoneError, Templates, WhatsAppClient, WhatsAppService, default_templates, mask_phone, normalize_phone, opted_in,
)
from gst.tests.api_helpers import login, make_client, onboard

APP_SECRET, VERIFY = "app-secret-test", "verify-token-test"
OWNER_PHONE = "919800000001"


class FakeMeta:
    """httpx transport standing in for graph.facebook.com."""

    def __init__(self, fail_for=()):
        self.requests, self.fail_for, self.n = [], set(fail_for), 0

    def __call__(self, request: httpx.Request):
        body = json.loads(request.content)
        self.requests.append((str(request.url), request.headers.get("authorization"), body))
        if body["to"] in self.fail_for:
            return httpx.Response(400, json={"error": {"code": 131026, "message": "Message undeliverable"}})
        self.n += 1
        return httpx.Response(200, json={"messages": [{"id": f"wamid.{self.n}"}]})


def live_service(meta: FakeMeta) -> WhatsAppService:
    return WhatsAppService(WhatsAppClient("live", "TOKEN", "PNID", "v21.0", transport=httpx.MockTransport(meta)))


def client(**kw):
    return make_client(wa_app_secret=APP_SECRET, wa_verify_token=VERIFY, **kw)


def db(c):
    return c.app_ref.state.session_factory()


def opt_in(c, phone="98000 00001"):
    r = c.put("/api/v1/me/whatsapp", json={"phone": phone, "opt_in": True, "consent": True})
    assert r.status_code == 200, r.text
    return r.json()


# --- templates & phones -----------------------------------------------------------------------------------------

def test_templates_are_valid_and_complete_in_english():
    t = default_templates()
    assert t.validate() == []
    assert set(t.raw["templates"]) == {"due_reminder", "overdue_reminder", "report_ready", "ca_overdue_copy"}
    for key, tpl in t.raw["templates"].items():
        assert tpl["category"] == "UTILITY" and tpl["body"]["en"] and tpl["footer"]["en"]
        assert "STOP" in tpl["footer"]["en"]
        rendered = t.render(key, "en", tpl["samples"])
        assert "{{" not in rendered and len(rendered) < 1024
    assert t.language_for("due_reminder", "kn") == "en"   # kn not approved yet -> English


@pytest.mark.parametrize("mutate, problem", [
    (lambda r: r["templates"]["due_reminder"]["body"].update(en="{{1}} is due {{2}} {{3}} on {{4}}."), "start or end"),
    (lambda r: r["templates"]["due_reminder"]["body"].update(en="Hi {{1}}{{2}} x {{3}} y {{4}} ok"), "adjacent"),
    (lambda r: r["templates"]["due_reminder"]["body"].update(en="Hi {{1}} and {{2}} ok"), "don't match"),
    (lambda r: r["templates"]["due_reminder"].update(category="MARKETING"), "UTILITY"),
    (lambda r: r["templates"]["due_reminder"]["samples"].pop(), "samples"),
])
def test_template_validator_catches_meta_rejections(mutate, problem):
    raw = copy.deepcopy(default_templates().raw)
    mutate(raw)
    assert any(problem in p for p in Templates(raw).validate())


@pytest.mark.parametrize("raw, out", [("9800000001", "919800000001"), ("+91 98000 00001", "919800000001"),
                                      ("098000-00001", "919800000001"), ("91 9800000001", "919800000001")])
def test_normalize_phone(raw, out):
    assert normalize_phone(raw) == out


@pytest.mark.parametrize("raw", ["12345", "5800000001", "+1 415 555 0100", "", None])
def test_normalize_phone_rejects(raw):
    with pytest.raises(PhoneError):
        normalize_phone(raw)


def test_mask_phone():
    assert mask_phone("919800000001") == "+91 ••••• 00001"


# --- client / service --------------------------------------------------------------------------------------------

def test_dry_run_records_but_does_not_count_as_sent():
    c = WhatsAppClient("dry_run")
    r = c.send_template("919800000001", "notice_shield_due_reminder", "en", ["a", "b", "c", "d"])
    assert (r.ok, r.status, r.wa_message_id) == (False, "dry_run", None)


def test_live_payload_shape_and_errors():
    meta = FakeMeta(fail_for={"919800000009"})
    c = WhatsAppClient("live", "TOKEN", "PNID", "v21.0", transport=httpx.MockTransport(meta))
    ok = c.send_template("919800000001", "notice_shield_report_ready", "en", ["S", "October 2026", "5", "4"], "2026-10")
    url, auth, body = meta.requests[0]
    assert ok.ok and ok.wa_message_id == "wamid.1"
    assert url == "https://graph.facebook.com/v21.0/PNID/messages" and auth == "Bearer TOKEN"
    assert body["template"]["name"] == "notice_shield_report_ready" and body["template"]["language"] == {"code": "en"}
    assert body["template"]["components"][1] == {"type": "button", "sub_type": "url", "index": "0",
                                                  "parameters": [{"type": "text", "text": "2026-10"}]}
    bad = c.send_template("919800000009", "x", "en", [])
    assert (bad.ok, bad.status) == (False, "failed") and "131026" in bad.error


def test_live_network_error_is_a_failure_not_a_crash():
    def boom(_):
        raise httpx.ConnectError("down")
    c = WhatsAppClient("live", "T", "P", transport=httpx.MockTransport(boom))
    assert c.send_text("919800000001", "hi").status == "failed"


def test_live_mode_requires_credentials(monkeypatch):
    from gst.settings import load_settings

    monkeypatch.setenv("GST_WA_MODE", "live")
    with pytest.raises(RuntimeError, match="GST_WA_TOKEN"):
        load_settings()


# --- consent ----------------------------------------------------------------------------------------------------

def test_opt_in_needs_explicit_consent_and_valid_phone():
    c = client()
    login(c); onboard(c)
    assert c.put("/api/v1/me/whatsapp", json={"phone": "9800000001", "opt_in": True}).json()["detail"] == "consent_required"
    assert c.put("/api/v1/me/whatsapp", json={"phone": "123", "opt_in": True, "consent": True}).json()["detail"] == "invalid_phone"
    v = opt_in(c)
    assert v["opted_in"] and v["phone"] == "+91 ••••• 00001" and v["mode"] == "dry_run"
    assert v["consent_text"].startswith("Send me GST reminders")
    with db(c) as s:
        u = s.execute(select(User)).scalars().one()
        assert u.wa_consent_version == "2026-12-01" and u.wa_opt_in_at is not None
    off = c.put("/api/v1/me/whatsapp", json={"opt_in": False}).json()
    assert off["opted_in"] is False and off["has_phone"] is True


def test_onboarding_with_whatsapp_opt_in():
    c = client()
    login(c)
    assert c.post("/api/v1/business", json={**_shop(), "wa_opt_in": True, "wa_phone": "abc"}).json()["detail"] == "invalid_phone"
    onboard(c, wa_phone="9800000001", wa_opt_in=True)
    assert c.get("/api/v1/me/whatsapp").json()["opted_in"] is True


def test_onboarding_phone_without_consent_sends_nothing():
    c = client()
    login(c)
    onboard(c, wa_phone="9800000001", wa_opt_in=False)
    v = c.get("/api/v1/me/whatsapp").json()
    assert v["has_phone"] and not v["opted_in"]


def _shop():
    from gst.tests.api_helpers import SHOP
    return SHOP


# --- reminders: channel routing ---------------------------------------------------------------------------------

def run_cron(c):
    return c.post("/api/v1/internal/reminders/run", headers={"x-internal-secret": "cron-secret"}).json()


def test_dry_run_still_emails_everyone():
    c = client()
    login(c); onboard(c); opt_in(c)
    c.email.sent.clear()
    r = run_cron(c)   # 15-11: GSTR-1 overdue (T+3), GSTR-3B due (T-5)
    assert r["reminders_sent"] == 2 and r["whatsapp"] == 0 and r["email"] == 2
    with db(c) as s:
        assert {m.status for m in s.execute(select(WhatsAppMessage)).scalars()} == {"dry_run"}


def test_live_whatsapp_replaces_owner_email_and_ca_gets_email():
    meta = FakeMeta()
    c = client(whatsapp=live_service(meta))
    login(c); onboard(c); opt_in(c)
    c.email.sent.clear()
    r = run_cron(c)
    assert r == {"reminders_sent": 2, "whatsapp": 2, "email": 1, "businesses": 1}
    assert [m.to for m in c.email.sent] == [("ca@example.test",)]          # CA copy of the overdue one, by email
    names = [b["template"]["name"] for _, _, b in meta.requests]
    assert sorted(names) == ["notice_shield_due_reminder", "notice_shield_overdue_reminder"]
    overdue = next(b for _, _, b in meta.requests if b["template"]["name"] == "notice_shield_overdue_reminder")
    assert [p["text"] for p in overdue["template"]["components"][0]["parameters"]] == [
        "Sri Ganesh Stores", "GSTR-1", "October 2026", "11-11-2026", "₹200"]
    with db(c) as s:
        assert {r.channel for r in s.execute(select(Reminder)).scalars()} == {"in_app", "whatsapp", "email"}
    assert run_cron(c)["reminders_sent"] == 0  # idempotent


def test_opted_in_ca_gets_whatsapp_copy_instead_of_email():
    meta = FakeMeta()
    c = client(whatsapp=live_service(meta))
    login(c, "owner@example.test"); onboard(c, ca_email="")
    token = c.post("/api/v1/ca/invite", json={"email": "ca@example.test"}).json()["url"].rsplit("/", 1)[1]
    c.post("/api/v1/auth/logout")
    login(c, "ca@example.test")
    c.post(f"/api/v1/ca/accept/{token}")
    opt_in(c, "9800000002")
    c.email.sent.clear()
    run_cron(c)   # owner not opted in -> owner by email; CA opted in -> CA by WhatsApp
    ca_msgs = [b for _, _, b in meta.requests if b["to"] == "919800000002"]
    assert [b["template"]["name"] for b in ca_msgs] == ["notice_shield_ca_overdue_copy"]
    assert all("ca@example.test" not in m.to + m.cc for m in c.email.sent)
    assert {m.to for m in c.email.sent} == {("owner@example.test",)}


def test_whatsapp_failure_falls_back_to_email():
    meta = FakeMeta(fail_for={OWNER_PHONE})
    c = client(whatsapp=live_service(meta))
    login(c); onboard(c); opt_in(c)
    c.email.sent.clear()
    r = run_cron(c)
    assert r["whatsapp"] == 0 and r["email"] == 2
    assert {m.to for m in c.email.sent} == {("owner@example.test",)}
    with db(c) as s:
        assert {m.status for m in s.execute(select(WhatsAppMessage)).scalars()} == {"failed"}


def test_opted_out_owner_gets_email_only():
    meta = FakeMeta()
    c = client(whatsapp=live_service(meta))
    login(c); onboard(c); opt_in(c)
    c.put("/api/v1/me/whatsapp", json={"opt_in": False})
    run_cron(c)
    assert meta.requests == []


# --- report ready -----------------------------------------------------------------------------------------------

def test_report_ready_once_per_day_and_never_for_demo():
    meta = FakeMeta()
    c = client(whatsapp=live_service(meta))
    login(c); onboard(c); opt_in(c)
    c.post("/api/v1/months/2026-10/check")
    c.post("/api/v1/months/2026-10/check")
    c.post("/api/v1/demo")
    sent = [b for _, _, b in meta.requests if b["template"]["name"] == "notice_shield_report_ready"]
    assert len(sent) == 1
    assert sent[0]["template"]["components"][1]["parameters"][0]["text"] == "2026-10"
    c.clock.advance(days=1)
    c.post("/api/v1/months/2026-10/check")
    assert len([b for _, _, b in meta.requests if b["template"]["name"] == "notice_shield_report_ready"]) == 2


def test_report_deeplink_redirects_to_month():
    c = client()
    r = c.get("/r/2026-10", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/#/month/2026-10"
    assert c.get("/r/evil.com", follow_redirects=False).status_code == 404


# --- webhook ----------------------------------------------------------------------------------------------------

def signed(c, payload, secret=APP_SECRET):
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return c.post("/api/v1/webhooks/whatsapp", content=raw, headers={"x-hub-signature-256": sig, "content-type": "application/json"})


def inbound(text, wa_id="wamid.in1", phone=OWNER_PHONE, mtype="text"):
    msg = {"from": phone, "id": wa_id, "timestamp": "1764000000", "type": mtype}
    if mtype == "text":
        msg["text"] = {"body": text}
    return {"object": "whatsapp_business_account", "entry": [{"id": "WABA", "changes": [{"field": "messages", "value": {
        "messaging_product": "whatsapp", "metadata": {"phone_number_id": "PNID"}, "messages": [msg]}}]}]}


def status_payload(wa_id, status, errors=None):
    st = {"id": wa_id, "status": status, "timestamp": "1764000000", "recipient_id": OWNER_PHONE}
    if errors:
        st["errors"] = errors
    return {"object": "whatsapp_business_account", "entry": [{"changes": [{"field": "messages", "value": {"statuses": [st]}}]}]}


def test_webhook_verification_handshake():
    c = client()
    ok = c.get("/api/v1/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": VERIFY, "hub.challenge": "1158201444"})
    assert ok.status_code == 200 and ok.text == "1158201444"
    assert c.get("/api/v1/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "nope", "hub.challenge": "x"}).status_code == 403
    assert make_client().get("/api/v1/webhooks/whatsapp", params={"hub.mode": "subscribe", "hub.verify_token": "", "hub.challenge": "x"}).status_code == 403


def test_webhook_rejects_bad_or_missing_signature():
    c = client()
    assert signed(c, inbound("STOP"), secret="wrong").status_code == 401
    raw = json.dumps(inbound("STOP")).encode()
    assert c.post("/api/v1/webhooks/whatsapp", content=raw).status_code == 401
    assert make_client().post("/api/v1/webhooks/whatsapp", content=raw).status_code == 503  # not configured


def test_stop_opts_out_every_account_with_that_number_and_start_restores():
    c = client()
    login(c, "owner@example.test"); onboard(c); opt_in(c)
    c.post("/api/v1/auth/logout")
    login(c, "other@example.test"); opt_in(c)   # same number on a second account
    assert signed(c, inbound(" Stop ")).json()["messages"] == 1
    with db(c) as s:
        users = s.execute(select(User)).scalars().all()
        assert all(not opted_in(u) for u in users)
        replies = [m.template for m in s.execute(select(WhatsAppMessage).where(WhatsAppMessage.kind == "text")).scalars()]
        assert replies == ["stopped"]
        assert s.execute(select(WhatsAppInbound)).scalars().one().outcome == "stop"
    assert signed(c, inbound("START", wa_id="wamid.in2")).status_code == 200
    with db(c) as s:
        assert all(opted_in(u) for u in s.execute(select(User)).scalars())


def test_duplicate_inbound_is_ignored():
    c = client()
    login(c); onboard(c); opt_in(c)
    signed(c, inbound("STOP"))
    assert signed(c, inbound("STOP")).json() == {"statuses": 0, "messages": 0, "duplicates": 1}


def test_other_text_gets_one_help_reply_per_day_and_no_text_is_stored():
    c = client()
    signed(c, inbound("what is my late fee?", wa_id="a"))
    signed(c, inbound("hello?", wa_id="b"))
    with db(c) as s:
        helps = s.execute(select(WhatsAppMessage).where(WhatsAppMessage.template == "help")).scalars().all()
        assert len(helps) == 1
        rows = s.execute(select(WhatsAppInbound)).scalars().all()
        assert [r.outcome for r in rows] == ["other_text", "other_text"]
        assert not hasattr(rows[0], "text")


def test_unsupported_message_types_are_recorded_for_v15():
    c = client()
    signed(c, inbound("", mtype="document"))
    with db(c) as s:
        assert s.execute(select(WhatsAppInbound)).scalars().one().outcome == "unsupported_type"


def test_delivery_statuses_update_in_order_and_failures_keep_error():
    meta = FakeMeta()
    c = client(whatsapp=live_service(meta))
    login(c); onboard(c); opt_in(c)
    c.post("/api/v1/months/2026-10/check")     # report_ready -> wamid.1
    signed(c, status_payload("wamid.1", "read"))
    signed(c, status_payload("wamid.1", "delivered"))   # late, out of order: must not downgrade
    with db(c) as s:
        assert s.execute(select(WhatsAppMessage)).scalars().one().status == "read"
    signed(c, status_payload("wamid.1", "failed", [{"code": 131047, "title": "Re-engagement message"}]))
    with db(c) as s:
        row = s.execute(select(WhatsAppMessage)).scalars().one()
        assert row.status == "failed" and "131047" in row.error


def test_non_whatsapp_objects_are_ignored():
    c = client()
    assert signed(c, {"object": "page", "entry": []}).json() == {"ignored": True}


def test_setup_doc_matches_the_templates_exactly():
    """docs/WHATSAPP_SETUP.md is what Chirag submits to Meta; it must match what the code sends."""
    from pathlib import Path

    doc = (Path(__file__).resolve().parents[2] / "docs" / "WHATSAPP_SETUP.md").read_text(encoding="utf-8")
    t = default_templates()
    for key, tpl in t.raw["templates"].items():
        assert f"`{tpl['meta_name']}`" in doc, key
        assert tpl["body"]["en"] in doc, key
        assert f"Footer: `{tpl['footer']['en']}`" in doc, key
        for sample in tpl["samples"]:
            assert f"`{sample}`" in doc, (key, sample)
    assert "/api/v1/webhooks/whatsapp" in doc and "GST_WA_VERIFY_TOKEN" in doc
