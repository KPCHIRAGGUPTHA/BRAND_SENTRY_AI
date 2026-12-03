"""Runtime settings from environment variables (no extra dependency).

GST_ENV            development | test | production
GST_DATABASE_URL   default sqlite:///gst/.data/gst.db
GST_FERNET_KEY     upload encryption key (required in production; dev key auto-generated in gst/.secrets/)
GST_SECRET_KEY     HMAC key for OTP codes and session tokens (same rule)
GST_INTERNAL_SECRET shared secret for /internal/* (cron); internal routes are disabled if unset
GST_EMAIL_BACKEND  console | resend   (console until the domain is ready)
GST_RESEND_API_KEY / GST_EMAIL_FROM  Resend API key and sender, e.g. "Notice Shield <no-reply@yourdomain.in>"
GST_ALLOW_TEST_2B  1 to accept GSTR-2B uploads in the internal JSON test format (dev/demo only)
GST_COOKIE_SECURE  1 to mark the session cookie Secure (default on in production)
GST_PUBLIC_BASE_URL base URL used in links sent to people (default http://localhost:5180)
GST_LLM_PROVIDER / GST_LLM_API_KEY / GST_LLM_MODEL  optional explanation rewording (off without a key)
GST_WA_MODE        dry_run (default: log only, email still sent) | live
GST_SENTRY_DSN     optional error monitoring (PII scrubbed)
GST_DEMO_LOGIN_TOKEN optional secret for the read-only demo login link /demo-login/<token>
GST_SEED_DEMO      1 to create/refresh the demo account at startup
GST_WA_TOKEN / GST_WA_PHONE_NUMBER_ID / GST_WA_APP_SECRET / GST_WA_VERIFY_TOKEN / GST_WA_API_VERSION
                   WhatsApp Cloud API credentials (all required in live mode; see docs/WHATSAPP_SETUP.md)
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
    public_base_url: str = "http://localhost:5180"
    share_link_days: int = 7
    ca_invite_days: int = 14
    llm_provider: str = "gemini"
    llm_api_key: str = ""
    llm_model: str = "gemini-2.5-flash"
    wa_mode: str = "dry_run"
    wa_token: str = ""
    wa_phone_number_id: str = ""
    wa_app_secret: str = ""
    wa_verify_token: str = ""
    wa_api_version: str = "v21.0"   # TODO-VERIFY against the current Graph API version at setup
    sentry_dsn: str = ""
    resend_api_key: str = ""
    email_from: str = ""
    demo_login_token: str = ""
    seed_demo: bool = False
    upload_rate_per_hour: int = 30
    extra: dict = field(default_factory=dict)

    @property
    def is_production(self) -> bool:
        return self.env == "production"


class ConfigError(RuntimeError):
    """Production configuration problems, all listed at once."""

    def __init__(self, problems):
        self.problems = list(problems)
        lines = "\n".join(f"  - {p}" for p in self.problems)
        super().__init__("Notice Shield cannot start. Fix these environment variables:\n"
                         f"{lines}\nSee docs/DEPLOY.md for what each one is.")


def normalize_database_url(url: str) -> str:
    """Neon/Render give postgres:// or postgresql:// URLs; SQLAlchemy needs the psycopg (v3) driver named."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def load_settings() -> Settings:
    env = _env("GST_ENV", "development").lower()
    production = env == "production"
    problems: list = []

    def secret(var: str, dev_file: str, generate) -> str:
        value = _env(var)
        if value:
            return value
        if production:
            problems.append(f"{var} is missing")
            return ""
        return _dev_secret(dev_file, generate)

    if production:
        database_url = _env("GST_DATABASE_URL")
        if not database_url:
            problems.append("GST_DATABASE_URL is missing (Neon Postgres connection string)")
        elif not database_url.startswith(("postgres://", "postgresql")):
            problems.append("GST_DATABASE_URL must be a Postgres URL in production (data on Render's disk is lost on restart)")
    else:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        database_url = _env("GST_DATABASE_URL", f"sqlite:///{(DATA_DIR / 'gst.db').as_posix()}")

    fernet_key = secret("GST_FERNET_KEY", "fernet.key", _new_fernet_key)
    if fernet_key:
        try:
            from cryptography.fernet import Fernet

            Fernet(fernet_key.encode())
        except Exception:
            problems.append("GST_FERNET_KEY is not a valid Fernet key (generate one with the command in docs/DEPLOY.md)")
    secret_key = secret("GST_SECRET_KEY", "secret.key", lambda: secrets.token_urlsafe(48))
    if production and secret_key and len(secret_key) < 32:
        problems.append("GST_SECRET_KEY is too short (use at least 32 random characters)")
    internal_secret = _env("GST_INTERNAL_SECRET")
    public_base_url = _env("GST_PUBLIC_BASE_URL", "http://localhost:5180").rstrip("/")
    if production:
        if not internal_secret:
            problems.append("GST_INTERNAL_SECRET is missing (the daily reminder job can't run without it)")
        if not public_base_url.startswith("https://"):
            problems.append("GST_PUBLIC_BASE_URL must be the https:// address of the site")
    email_backend = _env("GST_EMAIL_BACKEND", "console").lower()
    if email_backend not in ("console", "resend"):
        problems.append("GST_EMAIL_BACKEND must be console or resend")
    if email_backend == "resend":
        for var in ("GST_RESEND_API_KEY", "GST_EMAIL_FROM"):
            if not _env(var):
                problems.append(f"{var} is missing (required when GST_EMAIL_BACKEND=resend)")
    wa = _whatsapp_settings(problems)

    if problems:
        raise ConfigError(problems)
    return Settings(
        env=env,
        database_url=normalize_database_url(database_url),
        fernet_key=fernet_key,
        secret_key=secret_key,
        internal_secret=internal_secret,
        email_backend=email_backend,
        allow_test_2b=_flag("GST_ALLOW_TEST_2B", default=not production),
        cookie_secure=_flag("GST_COOKIE_SECURE", default=production),
        public_base_url=public_base_url,
        llm_provider=_env("GST_LLM_PROVIDER", "gemini").lower(),
        llm_api_key=_env("GST_LLM_API_KEY"),
        llm_model=_env("GST_LLM_MODEL", "gemini-2.5-flash"),
        sentry_dsn=_env("GST_SENTRY_DSN"),
        resend_api_key=_env("GST_RESEND_API_KEY"),
        email_from=_env("GST_EMAIL_FROM"),
        demo_login_token=_env("GST_DEMO_LOGIN_TOKEN"),
        seed_demo=_flag("GST_SEED_DEMO"),
        **wa,
    )


def _whatsapp_settings(problems: list) -> dict:
    mode = _env("GST_WA_MODE", "dry_run").lower()
    values = {
        "wa_mode": mode,
        "wa_token": _env("GST_WA_TOKEN"),
        "wa_phone_number_id": _env("GST_WA_PHONE_NUMBER_ID"),
        "wa_app_secret": _env("GST_WA_APP_SECRET"),
        "wa_verify_token": _env("GST_WA_VERIFY_TOKEN"),
        "wa_api_version": _env("GST_WA_API_VERSION", "v21.0"),
    }
    if mode not in ("dry_run", "live"):
        problems.append("GST_WA_MODE must be dry_run or live")
    if mode == "live":
        for k in ("wa_token", "wa_phone_number_id", "wa_app_secret", "wa_verify_token"):
            if not values[k]:
                problems.append(f"GST_{k.upper()} is missing (required when GST_WA_MODE=live)")
    return values
