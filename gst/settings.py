"""Runtime settings from environment variables (no extra dependency).

GST_ENV            development | test | production
GST_DATABASE_URL   default sqlite:///gst/.data/gst.db
GST_FERNET_KEY     upload encryption key (required in production; dev key auto-generated in gst/.secrets/)
GST_SECRET_KEY     HMAC key for OTP codes and session tokens (same rule)
GST_INTERNAL_SECRET shared secret for /internal/* (cron); internal routes are disabled if unset
GST_EMAIL_BACKEND  console | resend   (console until the domain is ready)
GST_ALLOW_TEST_2B  1 to accept GSTR-2B uploads in the internal JSON test format (dev/demo only)
GST_COOKIE_SECURE  1 to mark the session cookie Secure (default on in production)
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

GST_DIR = Path(__file__).resolve().parent
SECRETS_DIR = GST_DIR / ".secrets"
DATA_DIR = GST_DIR / ".data"


def _flag(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    return default if value is None else value.strip().lower() in {"1", "true", "yes", "on"}


def _dev_secret(name: str, generate) -> str:
    """Read a dev-only secret from gst/.secrets/, creating it on first use. Never used in production."""
    SECRETS_DIR.mkdir(parents=True, exist_ok=True)
    path = SECRETS_DIR / name
    if not path.exists():
        path.write_text(generate(), encoding="utf-8")
    return path.read_text(encoding="utf-8").strip()


def _new_fernet_key() -> str:
    from cryptography.fernet import Fernet

    return Fernet.generate_key().decode()


@dataclass
class Settings:
    env: str = "development"
    database_url: str = ""
    fernet_key: str = ""
    secret_key: str = ""
    internal_secret: str = ""
    email_backend: str = "console"
    allow_test_2b: bool = False
    cookie_secure: bool = False
    max_upload_bytes: int = 5 * 1024 * 1024
    # OTP and rate limits (security choices, not GST law)
    otp_digits: int = 6
    otp_ttl_minutes: int = 10
    otp_max_attempts: int = 5
    otp_requests_per_email_per_hour: int = 5
    otp_requests_per_ip_per_hour: int = 20
    otp_verifies_per_ip_per_hour: int = 30
    session_days: int = 30
    extra: dict = field(default_factory=dict)

    @property
    def is_production(self) -> bool:
        return self.env == "production"


def load_settings() -> Settings:
    env = os.environ.get("GST_ENV", "development").strip().lower()
    production = env == "production"

    def secret(var: str, dev_file: str, generate) -> str:
        value = os.environ.get(var, "").strip()
        if value:
            return value
        if production:
            raise RuntimeError(f"{var} must be set in production")
        return _dev_secret(dev_file, generate)

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    return Settings(
        env=env,
        database_url=os.environ.get("GST_DATABASE_URL", f"sqlite:///{(DATA_DIR / 'gst.db').as_posix()}"),
        fernet_key=secret("GST_FERNET_KEY", "fernet.key", _new_fernet_key),
        secret_key=secret("GST_SECRET_KEY", "secret.key", lambda: secrets.token_urlsafe(48)),
        internal_secret=os.environ.get("GST_INTERNAL_SECRET", "").strip(),
        email_backend=os.environ.get("GST_EMAIL_BACKEND", "console").strip().lower(),
        allow_test_2b=_flag("GST_ALLOW_TEST_2B", default=not production),
        cookie_secure=_flag("GST_COOKIE_SECURE", default=production),
    )
