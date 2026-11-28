"""Playwright smoke test: sign in -> onboard -> upload + map -> 2B -> figures -> check -> send to CA (link + ZIP)
-> open the share link signed-out. Runs a real server (API + built web app) on a free port.

Skipped unless Playwright is installed and the web app is built:
    pip install -r gst/requirements-e2e.txt && python -m playwright install chromium
    npm --prefix gst/web run build
"""
import os
import re
import socket
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")
WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist" / "index.html"
if not WEB_DIST.exists():
    pytest.skip("web app not built (npm --prefix gst/web run build)", allow_module_level=True)

import uvicorn  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402

from gst.api.app import create_app  # noqa: E402
from gst.clock import FixedClock  # noqa: E402
from gst.notify.email import ConsoleEmailBackend  # noqa: E402
from gst.settings import Settings  # noqa: E402

GOLDEN = Path(__file__).resolve().parents[1] / "golden" / "2026-10-purchases"
pytestmark = pytest.mark.e2e


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    db = tmp_path_factory.mktemp("e2e") / "e2e.db"
    settings = Settings(env="test", database_url=f"sqlite:///{db.as_posix()}", fernet_key=Fernet.generate_key().decode(),
                        secret_key="e2e-secret", allow_test_2b=True, public_base_url=base)
    email = ConsoleEmailBackend()
    app = create_app(settings=settings, clock=FixedClock(datetime(2026, 11, 15, 6, 0)), email_backend=email)
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield base, email
    srv.should_exit = True
    thread.join(timeout=5)


def test_upload_report_and_ca_bundle(server, tmp_path):
    base, email = server
    with pw.sync_playwright() as p:
        # Default: Playwright's bundled Chromium (CI). GST_E2E_CHANNEL=msedge uses the installed Edge instead.
        channel = os.environ.get("GST_E2E_CHANNEL") or None
        browser = p.chromium.launch(channel=channel)
        ctx = browser.new_context(viewport={"width": 360, "height": 740}, accept_downloads=True)
        page = ctx.new_page()

        # Sign in with an emailed code
        page.goto(f"{base}/#/login")
        page.get_by_label("Your email").fill("owner@shop.test")
        page.get_by_role("button", name="Send me a code").click()
        page.get_by_label("6-digit code").wait_for()
        code = re.search(r"\b(\d{6})\b", email.sent[-1].subject).group(1)
        page.get_by_label("6-digit code").fill(code)
        page.get_by_role("button", name="Sign in").click()

        # Onboarding
        page.get_by_label("Business name").fill("Sri Ganesh Stores")
        page.get_by_label("GSTIN").fill("29AAAAA0001A1ZX")
        page.get_by_text("Valid GSTIN — Karnataka").wait_for()
        page.get_by_label("CA email").fill("ca@shop.test")
        page.get_by_role("button", name="Continue").click()
        page.get_by_role("button", name="Go to my months").click()
        page.get_by_role("button", name=re.compile("October 2026")).click()

        # Purchase register -> column mapping
        with page.expect_file_chooser() as fc:
            page.locator(".input-row", has_text="Purchase register").get_by_role("button", name="Upload").click()
        fc.value.set_files(str(GOLDEN / "purchases.csv"))
        page.get_by_role("button", name="These are right").click()
        page.get_by_text("purchases.csv · ✓ 14 rows read").wait_for()

        # GSTR-2B (test format)
        with page.expect_file_chooser() as fc:
            page.locator(".input-row", has_text="GSTR-2B").get_by_role("button", name="Upload").click()
        fc.value.set_files(str(GOLDEN / "gstr2b.json"))
        page.get_by_text("gstr2b.json · ✓ 15 rows read").wait_for()

        # Typed 3B / GSTR-1 figures
        page.get_by_role("button", name="Type figures").click()
        for cell, value in {"3.1a-cgst": "6300", "3.1a-sgst": "6300", "3.1d-cgst": "900", "3.1d-sgst": "900",
                            "4A5-igst": "7920", "4A5-cgst": "5140", "4A5-sgst": "5140",
                            "gstr1-cgst": "6300", "gstr1-sgst": "6300"}.items():
            page.locator(f'[id="{cell}"]').fill(value)
        page.get_by_role("button", name="Save").click()

        # GSTR-1 filed on time, then check
        page.get_by_label("GSTR-1 Filed on").fill("2026-11-10")
        page.locator(".input-row", has_text="GSTR-1").get_by_role("button", name="Mark as filed").click()
        page.get_by_text("GSTR-1: Filed on 10 Nov 2026").first.wait_for()
        page.get_by_role("button", name="Check now").click()
        page.get_by_text("Fix now before filing").wait_for()
        page.get_by_text("Your 3B claims ₹2,360 more input tax credit than your GSTR-2B allows.", exact=False).wait_for()
        assert page.get_by_text("5 to fix · 5 to check").is_visible()

        # Send to CA: share link + ZIP
        page.get_by_role("button", name=re.compile("Send to my CA")).click()
        page.get_by_role("button", name="Create a link for my CA").click()
        page.get_by_text("Link ready").wait_for()
        share_url = page.locator(".sheet .chase").inner_text().strip()
        assert share_url.startswith(f"{base}/#/s/")
        wa = page.get_by_role("link", name="Send on WhatsApp").get_attribute("href")
        assert wa.startswith("https://wa.me/") and "Notice%20Shield" in wa
        with page.expect_download() as dl:
            page.get_by_role("link", name="Download everything (ZIP)").click()
        zpath = tmp_path / "bundle.zip"
        dl.value.save_as(zpath)
        names = set(zipfile.ZipFile(zpath).namelist())
        assert {"29AAAAA0001A1ZX-2026-10-summary.pdf", "29AAAAA0001A1ZX-2026-10-findings.xlsx",
                "uploads/purchase_register-purchases.csv", "uploads/gstr2b-gstr2b.json"} <= names

        # The CA opens the link without an account
        ca = browser.new_context(viewport={"width": 360, "height": 740}, accept_downloads=True).new_page()
        ca.goto(share_url)
        ca.get_by_role("heading", name="Sri Ganesh Stores").wait_for()
        ca.get_by_text("Fix now before filing").wait_for()
        ca.get_by_text("2 purchase bill(s) with ₹2,160 tax", exact=False).wait_for()
        with ca.expect_download() as dl:
            ca.get_by_role("link", name="PDF summary").click()
        assert Path(dl.value.path()).read_bytes().startswith(b"%PDF")
        browser.close()
