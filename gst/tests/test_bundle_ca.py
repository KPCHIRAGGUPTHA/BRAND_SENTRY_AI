"""Send-to-CA bundle (PDF, Excel, ZIP), share links, Invite-your-CA and the read-only CA view."""
import io
import re
import zipfile
from pathlib import Path

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from gst.db.models import AuditLog, Event
from gst.explain.corpus import Corpus
from gst.tests.api_helpers import GOLDEN, last_code, login, make_client, onboard, upload
from gst.tests.test_api import _load_purchase_golden

FIXTURE_CORPUS = Path(__file__).parent / "fixtures" / "corpus"


@pytest.fixture
def owner():
    c = make_client(corpus=Corpus.load(FIXTURE_CORPUS))
    login(c, "owner@example.test")
    onboard(c)
    _load_purchase_golden(c)
    assert c.post("/api/v1/months/2026-10/check").status_code == 200
    return c


def db(c):
    return c.app_ref.state.session_factory()


# --- report view with sentences and explanations ------------------------------------------------

def test_report_has_sentences_explanations_and_counts(owner):
    r = owner.get("/api/v1/months/2026-10/report").json()
    by = {f["code"]: f for f in r["findings"]}
    assert by["C2_EXCESS_ITC"]["text"].startswith("Your 3B claims ₹2,360 more input tax credit")
    e = by["C2_EXCESS_ITC"]["explanation"]
    assert e["status"] == "SUPPORTED" and "DRC-01C" in e["citations"][0]["quote"]
    assert by["C7_ITC_HEAD_MISMATCH"]["explanation"]["text"].endswith("Ask your CA about this.")
    gstr1, gstr3b = [f for f in r["findings"] if f["code"] == "C6_FILING_STATUS"]
    assert gstr1["light"] == "green" and gstr1["explanation"] is None     # green: no explanation
    assert gstr3b["explanation"]["status"] == "CONTRADICTED"              # fixture s47 says [Omitted]
    assert r["summary"] == {"red": 5, "yellow": 5, "late_fee_paise": 0}   # 15 Nov: 3B due soon (yellow), not late
    assert all(n["text"] for n in r["not_checked"]) and r["llm_used"] is False


def test_board_and_month_return_lines_come_from_backend(owner):
    m = owner.get("/api/v1/months/2026-10").json()
    assert m["returns"][0]["text"] == "GSTR-1: Filed on 10 Nov 2026"
    assert m["role"] == "owner"


# --- downloads ---------------------------------------------------------------------------------------

def test_pdf_download(owner):
    r = owner.get("/api/v1/months/2026-10/report.pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF") and len(r.content) > 2000
    assert 'filename="29AAAAA0001A1ZX-2026-10-summary.pdf"' in r.headers["content-disposition"]


def test_excel_has_a_sheet_per_check_and_every_invoice(owner):
    r = owner.get("/api/v1/months/2026-10/report.xlsx")
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Summary", "Findings", "C1 Sales tax vs 3B", "C2 ITC vs 2B", "C3 Bills vs 2B", "C4 2B vs books",
                             "C5 GSTR-1A warning", "C6 Filing", "C7 Tax type", "Supplier chase list", "Not checked"]
    c3 = [[c for c in row] for row in wb["C3 Bills vs 2B"].iter_rows(values_only=True)]
    numbers = {row[5] for row in c3[1:]}
    assert {"SLT/003", "101", "102", "AB/78", "AB/78A", "P-900", "P-901"} <= numbers
    chase = list(wb["Supplier chase list"].iter_rows(values_only=True))
    assert chase[1][0] == "Sri Lakshmi Traders" and chase[1][3] == 720
    assert wb["C1 Sales tax vs 3B"]["A1"].value == "Nothing found."
    assert float(wb["Summary"]["B7"].value) == 0.0


def test_zip_bundle_contains_pdf_excel_report_and_originals(owner):
    r = owner.get("/api/v1/months/2026-10/bundle.zip")
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    assert {"29AAAAA0001A1ZX-2026-10-summary.pdf", "29AAAAA0001A1ZX-2026-10-findings.xlsx",
            "29AAAAA0001A1ZX-2026-10-report.json", "uploads/purchase_register-purchases.csv",
            "uploads/gstr2b-gstr2b.json", "uploads/typed-figures.json", "README.txt"} == names
    assert z.read("uploads/purchase_register-purchases.csv") == (GOLDEN / "2026-10-purchases" / "purchases.csv").read_bytes()
    with db(owner) as s:
        assert [e.props["channel"] for e in s.execute(select(Event).where(Event.name == "bundle_sent")).scalars()] == ["zip"]


def test_downloads_need_a_report(owner):
    assert owner.get("/api/v1/months/2026-09/report.pdf").status_code == 404


# --- share links -------------------------------------------------------------------------------------

def test_share_link_is_read_only_expiring_and_revocable(owner):
    link = owner.post("/api/v1/months/2026-10/share", json={}).json()
    assert link["url"] == f"http://localhost:5180/#/s/{link['token']}"
    anon = make_client(corpus=Corpus.load(FIXTURE_CORPUS))
    anon.app_ref.state.session_factory = owner.app_ref.state.session_factory  # same DB, no cookie
    anon.app_ref.state.settings = owner.app_ref.state.settings
    anon.app_ref.state.clock = owner.app_ref.state.clock
    resp = anon.get(f"/api/v1/share/{link['token']}")
    shared = resp.json()
    assert shared["business_name"] == "Sri Ganesh Stores" and shared["report"]["overall"] == "red"
    assert shared["gstin"] == "•••••••••••A1ZX"                                   # masked except last 4
    assert resp.headers["x-robots-tag"] == "noindex, nofollow, noarchive"
    assert resp.headers["referrer-policy"] == "no-referrer"
    pdf = anon.get(f"/api/v1/share/{link['token']}/report.pdf")
    assert pdf.content.startswith(b"%PDF") and 'filename="gst-check-2026-10-summary.pdf"' in pdf.headers["content-disposition"]
    xlsx = anon.get(f"/api/v1/share/{link['token']}/report.xlsx")
    wb = load_workbook(io.BytesIO(xlsx.content))
    assert wb["Summary"]["B2"].value == "•••••••••••A1ZX" and "29AAAAA0001A1ZX" not in xlsx.headers["content-disposition"]
    # Raw registers are never reachable with only a share link.
    assert anon.get("/api/v1/months/2026-10/bundle.zip").status_code == 401
    assert owner.get("/api/v1/months/2026-10/share-links").json()["links"][0]["views"] == 3
    # Expiry (7 days) and revocation.
    owner.clock.advance(days=7, seconds=1)
    assert anon.get(f"/api/v1/share/{link['token']}").status_code == 410
    owner.clock.advance(days=-7, seconds=-1)
    owner.delete(f"/api/v1/share-links/{link['id']}")
    assert anon.get(f"/api/v1/share/{link['token']}").status_code == 410
    assert anon.get("/api/v1/share/not-a-token").status_code == 404
    with db(owner) as s:
        assert s.execute(select(AuditLog).where(AuditLog.action == "share_view")).scalars().all()


def test_share_link_bounds(owner):
    assert owner.post("/api/v1/months/2026-10/share", json={"days": 31}).status_code == 422
    assert owner.post("/api/v1/months/2026-10/share", json={"days": 30}).status_code == 200


# --- Invite your CA + CA view ------------------------------------------------------------------------

def _invite_and_accept(owner, ca_email="ca@example.test"):
    r = owner.post("/api/v1/ca/invite", json={}).json()
    assert r["emailed_to"] == "ca@example.test" and r["pending"]["email"] == "ca@example.test"
    token = r["url"].rsplit("/", 1)[1]
    invite_mail = owner.email.sent[-1]
    assert token in invite_mail.body and invite_mail.to == ("ca@example.test",)
    owner.post("/api/v1/auth/logout")
    login(owner, ca_email)
    accepted = owner.post(f"/api/v1/ca/accept/{token}").json()
    return accepted["business_id"], token


def test_ca_invite_accept_and_read_only_view(owner):
    bid, token = _invite_and_accept(owner)
    me = owner.get("/api/v1/me").json()
    assert me["ca_clients"] == 1 and me["business"] is None
    clients = owner.get("/api/v1/ca/clients").json()["clients"]
    assert [c["name"] for c in clients] == ["Sri Ganesh Stores"] and clients[0]["light"] == "red"
    q = f"?client={bid}"
    assert owner.get(f"/api/v1/months{q}").json()["months"][0]["period"] == "2026-10"
    assert owner.get(f"/api/v1/months/2026-10{q}").json()["role"] == "ca"
    assert owner.get(f"/api/v1/months/2026-10/report{q}").json()["overall"] == "red"
    assert owner.get(f"/api/v1/months/2026-10/bundle.zip{q}").status_code == 200
    # CA may mark filed; everything else is read-only.
    assert owner.patch(f"/api/v1/months/2026-10/returns/gstr3b{q}", json={"filed": True, "filed_on": "2026-11-15"}).status_code == 200
    assert owner.post(f"/api/v1/months/2026-10/check{q}").json()["detail"] == "read_only"
    assert owner.put(f"/api/v1/months/2026-10/figures{q}", json={}).json()["detail"] == "read_only"
    assert owner.post(f"/api/v1/months/2026-10/share{q}", json={}).json()["detail"] == "read_only"
    assert upload(owner, "2026-10", "purchase_register", b"a", "x.csv").status_code in (403, 409)
    # The token is single-use.
    assert owner.post(f"/api/v1/ca/accept/{token}").status_code == 410


def test_ca_cannot_see_other_businesses(owner):
    bid, _ = _invite_and_accept(owner)
    assert owner.get(f"/api/v1/months?client={bid + 1}").status_code == 404
    assert owner.get("/api/v1/months?client=abc").status_code == 404


def test_owner_revokes_ca(owner):
    bid, _ = _invite_and_accept(owner)
    owner.post("/api/v1/auth/logout")
    login(owner, "owner@example.test")
    assert owner.get("/api/v1/ca/link").json()["active"]["email"] == "ca@example.test"
    assert owner.delete("/api/v1/ca/link").json() == {"active": None, "pending": None}
    owner.post("/api/v1/auth/logout")
    login(owner, "ca@example.test")
    assert owner.get(f"/api/v1/months?client={bid}").status_code == 404
    assert owner.get("/api/v1/ca/clients").json()["clients"] == []


def test_invite_edge_cases(owner):
    r = owner.post("/api/v1/ca/invite", json={}).json()
    token = r["url"].rsplit("/", 1)[1]
    assert owner.post(f"/api/v1/ca/accept/{token}").json()["detail"] == "cannot_invite_self"
    new = owner.post("/api/v1/ca/invite", json={"email": "other@example.test"}).json()
    assert new["pending"]["email"] == "other@example.test"
    owner.post("/api/v1/auth/logout")
    login(owner, "x@example.test")
    assert owner.post(f"/api/v1/ca/accept/{token}").status_code == 410   # replaced by the newer invite
    with db(owner) as s:
        assert [e.name for e in s.execute(select(Event).where(Event.name == "ca_invited")).scalars()] == ["ca_invited"] * 2


def test_invite_expires(owner):
    token = owner.post("/api/v1/ca/invite", json={}).json()["url"].rsplit("/", 1)[1]
    owner.clock.advance(days=14, seconds=1)
    owner.post("/api/v1/auth/logout")
    login(owner, "ca@example.test")
    assert owner.post(f"/api/v1/ca/accept/{token}").status_code == 410


def test_explanations_opt_in_toggle(owner):
    b = owner.get("/api/v1/business").json()
    assert b["explanations_enabled"] is False and b["llm_available"] is False and b["role"] == "owner"
    assert owner.patch("/api/v1/business", json={"explanations_enabled": True}).json()["explanations_enabled"] is True
