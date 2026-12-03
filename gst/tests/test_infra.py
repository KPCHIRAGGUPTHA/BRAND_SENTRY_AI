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


PROD_VARS = ("GST_DATABASE_URL", "GST_FERNET_KEY", "GST_SECRET_KEY", "GST_INTERNAL_SECRET", "GST_PUBLIC_BASE_URL",
             "GST_WA_MODE", "GST_WA_TOKEN", "GST_WA_PHONE_NUMBER_ID", "GST_WA_APP_SECRET", "GST_WA_VERIFY_TOKEN")


def _clean_env(monkeypatch):
    for v in PROD_VARS:
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("GST_ENV", "production")


def test_production_lists_every_missing_setting_at_once(monkeypatch):
    from gst.settings import ConfigError, load_settings

    _clean_env(monkeypatch)
    with pytest.raises(ConfigError) as err:
        load_settings()
    text = str(err.value)
    for var in ("GST_DATABASE_URL", "GST_FERNET_KEY", "GST_SECRET_KEY", "GST_INTERNAL_SECRET", "GST_PUBLIC_BASE_URL"):
        assert var in text
    assert len(err.value.problems) == 5 and "docs/DEPLOY.md" in text


def test_production_rejects_bad_values_and_live_whatsapp_without_meta_secrets(monkeypatch):
    from gst.settings import ConfigError, load_settings

    _clean_env(monkeypatch)
    monkeypatch.setenv("GST_DATABASE_URL", "sqlite:///x.db")
    monkeypatch.setenv("GST_FERNET_KEY", "not-a-key")
    monkeypatch.setenv("GST_SECRET_KEY", "short")
    monkeypatch.setenv("GST_INTERNAL_SECRET", "x" * 32)
    monkeypatch.setenv("GST_PUBLIC_BASE_URL", "http://insecure.example")
    monkeypatch.setenv("GST_WA_MODE", "live")
    with pytest.raises(ConfigError) as err:
        load_settings()
    problems = " | ".join(err.value.problems)
    for expected in ("must be a Postgres URL", "not a valid Fernet key", "too short", "https://",
                     "GST_WA_TOKEN", "GST_WA_PHONE_NUMBER_ID", "GST_WA_APP_SECRET", "GST_WA_VERIFY_TOKEN"):
        assert expected in problems


def test_production_settings_ok(monkeypatch):
    from gst.settings import load_settings

    _clean_env(monkeypatch)
    monkeypatch.setenv("GST_DATABASE_URL", "postgresql://u:p@ep-x.neon.tech/db?sslmode=require")
    monkeypatch.setenv("GST_FERNET_KEY", Fernet.generate_key().decode())
    monkeypatch.setenv("GST_SECRET_KEY", "x" * 40)
    monkeypatch.setenv("GST_INTERNAL_SECRET", "y" * 32)
    monkeypatch.setenv("GST_PUBLIC_BASE_URL", "https://noticeshield.example/")
    s = load_settings()
    assert s.is_production and s.cookie_secure and not s.allow_test_2b and s.wa_mode == "dry_run"
    assert s.database_url == "postgresql+psycopg://u:p@ep-x.neon.tech/db?sslmode=require"
    assert s.public_base_url == "https://noticeshield.example"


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
