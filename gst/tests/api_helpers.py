"""Shared helpers for API tests: an app on in-memory SQLite with a fixed clock and console email."""
from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from gst.api.app import create_app
from gst.clock import FixedClock
from gst.notify.email import ConsoleEmailBackend
from gst.settings import Settings

GOLDEN = Path(__file__).with_name("golden")
SHOP = {
    "name": "Sri Ganesh Stores", "gstin": "29AAAAA0001A1ZX", "business_type": "retail",
    "filing_frequency": "monthly", "turnover_band": "upto_1_5cr",
    "ca_name": "R. Kumar & Co", "ca_email": "ca@example.test", "ca_phone": "9800000000",
}


def make_client(now=datetime(2026, 11, 15, 6, 0), corpus=None, rewriter=None, whatsapp=None, **overrides):
    values = dict(env="test", database_url="sqlite://", fernet_key=Fernet.generate_key().decode(),
                  secret_key="test-secret", internal_secret="cron-secret", allow_test_2b=True)
    values.update(overrides)
    settings = Settings(**values)
    clock = FixedClock(now)
    email = ConsoleEmailBackend()
    app = create_app(settings=settings, clock=clock, email_backend=email, create_schema=True, corpus=corpus,
                     rewriter=rewriter, whatsapp=whatsapp)
    client = TestClient(app)
    client.headers.update({"X-Requested-With": "notice-shield"})  # what the web app sends (CSRF check)
    client.clock, client.email, client.app_ref = clock, email, app
    return client


def last_code(client, email):
    for message in reversed(client.email.sent):
        if email in message.to:
            return re.search(r"\b(\d{6})\b", message.subject).group(1)
    raise AssertionError("no code sent")


def login(client, email="owner@example.test"):
    assert client.post("/api/v1/auth/otp/request", json={"email": email}).status_code == 200
    r = client.post("/api/v1/auth/otp/verify", json={"email": email, "code": last_code(client, email)})
    assert r.status_code == 200, r.text
    return r.json()


def onboard(client, **changes):
    r = client.post("/api/v1/business", json={**SHOP, **changes})
    assert r.status_code == 200, r.text
    return r.json()


def upload(client, period, kind, path_or_bytes, filename=None, demo=False):
    content = path_or_bytes if isinstance(path_or_bytes, bytes) else Path(path_or_bytes).read_bytes()
    name = filename or (Path(path_or_bytes).name if not isinstance(path_or_bytes, bytes) else "file.csv")
    url = f"/api/v1/months/{period}/uploads" + ("?demo=1" if demo else "")
    return client.post(url, data={"kind": kind}, files={"file": (name, content)})
