"""Migrations match the models; production refuses to start without secrets; encryption round-trips."""
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from cryptography.fernet import Fernet
from sqlalchemy import create_engine

from gst.api.app import migrate
from gst.db.models import Base
from gst.security.crypto import FileCipher


def test_alembic_migrations_produce_exactly_the_model_schema(tmp_path):
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    migrate(url)
    engine = create_engine(url)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], f"Models changed without a migration: {diff}"


def test_production_requires_secrets(monkeypatch):
    from gst.settings import load_settings

    monkeypatch.setenv("GST_ENV", "production")
    monkeypatch.delenv("GST_FERNET_KEY", raising=False)
    monkeypatch.delenv("GST_SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GST_FERNET_KEY"):
        load_settings()
    monkeypatch.setenv("GST_FERNET_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("GST_SECRET_KEY", "x" * 40)
    s = load_settings()
    assert s.is_production and s.cookie_secure and not s.allow_test_2b


def test_cipher_round_trip_and_wrong_key():
    a, b = FileCipher(Fernet.generate_key().decode()), FileCipher(Fernet.generate_key().decode())
    token = a.encrypt(b"secret register")
    assert a.decrypt(token) == b"secret register"
    with pytest.raises(ValueError):
        b.decrypt(token)


def test_dev_secrets_are_gitignored():
    import subprocess
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    out = subprocess.run(["git", "check-ignore", "gst/.secrets/fernet.key", "gst/.data/gst.db"], cwd=root,
                         capture_output=True, text=True)
    assert out.stdout.split() == ["gst/.secrets/fernet.key", "gst/.data/gst.db"]


@pytest.mark.skipif(not (Path(__file__).resolve().parents[1] / "web" / "dist" / "index.html").exists(),
                    reason="web app not built (npm --prefix gst/web run build)")
def test_api_serves_the_built_web_app_on_the_same_origin():
    from gst.tests.api_helpers import make_client

    c = make_client()
    page = c.get("/")
    assert page.status_code == 200 and '<div id="root">' in page.text
    assert c.get("/month/2026-10").status_code == 200          # SPA fallback
    assert c.get("/api/v1/health").json()["status"] == "ok"   # API still wins
    assert c.get("/api/v1/me").status_code == 401
