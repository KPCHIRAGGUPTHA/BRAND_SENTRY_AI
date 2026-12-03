"""Notice Shield API. One service serves the API under /api/v1 and the built web app (same origin,
so the session cookie is first-party on phones)."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from gst.api import routes_auth, routes_business, routes_ca, routes_months, routes_share, routes_whatsapp
from gst.api.deps import get_db
from gst.api.security import BodySizeLimit, RateLimiter, csrf_problem, security_headers
from gst.branding import PRODUCT_NAME
from gst.clock import Clock
from gst.db.models import Base
from gst.explain.corpus import Corpus
from gst.explain.llm import make_rewriter
from gst.db.session import make_engine, make_session_factory
from gst.notify.email import EmailBackend, make_email_backend
from gst.notify.whatsapp import WhatsAppClient, WhatsAppService
from gst.notify.runner import run_reminders
from gst.rules import RuleNotAvailable, default_rules
from gst.security.crypto import FileCipher, constant_time_equal
from gst.services.auth import AuthError
from gst.services.months import encrypt_legacy_figures
from gst.services.uploads import UploadError
from gst.settings import GST_DIR, Settings, load_settings

WEB_DIST = GST_DIR / "web" / "dist"
logging.basicConfig(level=logging.INFO)


def migrate(url: str) -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(GST_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(GST_DIR / "db" / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")


def create_app(settings: Optional[Settings] = None, clock: Optional[Clock] = None,
               email_backend: Optional[EmailBackend] = None, create_schema: bool = False,
               corpus: Optional[Corpus] = None, rewriter=None, whatsapp: Optional[WhatsAppService] = None) -> FastAPI:
    settings = settings or load_settings()
    app = FastAPI(title=f"{PRODUCT_NAME} API", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
    engine = make_engine(settings.database_url)
    if create_schema:
        Base.metadata.create_all(engine)  # tests: fast in-memory schema
    else:
        migrate(settings.database_url)
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = make_session_factory(engine)
    app.state.clock = clock or Clock()
    app.state.email_backend = email_backend or make_email_backend(settings.email_backend, settings.resend_api_key,
                                                                  settings.email_from)
    if settings.is_production and settings.email_backend == "console":
        logging.getLogger("gst").warning(
            "GST_EMAIL_BACKEND=console in production: sign-in codes and reminders only appear in these logs. "
            "Set up Resend before inviting real users (docs/DEPLOY.md).")
    app.state.cipher = FileCipher(settings.fernet_key)
    app.state.rules = default_rules()
    app.state.corpus = corpus or Corpus.load()
    app.state.whatsapp = whatsapp or WhatsAppService(WhatsAppClient(
        settings.wa_mode, settings.wa_token, settings.wa_phone_number_id, settings.wa_api_version))
    app.state.rewriter = rewriter if rewriter is not None else make_rewriter(settings.llm_provider, settings.llm_api_key, settings.llm_model)
    if settings.sentry_dsn:
        from gst.monitoring import init_sentry

        init_sentry(settings.sentry_dsn, settings.env)

    # Startup tasks (idempotent): encrypt any figures saved before encryption; refresh the shared demo account.
    with app.state.session_factory() as db:
        encrypt_legacy_figures(db, app.state.cipher)
        if settings.seed_demo:
            from gst.explain.explainer import explain_report
            from gst.services.seed_demo import seed_demo_account

            seed_demo_account(db, app.state.rules, app.state.cipher, app.state.clock.today_ist(), app.state.clock.now_utc(),
                              explain_fn=lambda report: explain_report(report, app.state.corpus, None))

    @app.middleware("http")
    async def _hardening(request, call_next):
        """CSRF check for state-changing API calls, then security headers on every response."""
        problem = csrf_problem(request, settings.public_base_url)
        response = JSONResponse({"detail": problem}, status_code=403) if problem else await call_next(request)
        security_headers(response, settings.is_production)
        return response

    app.add_middleware(BodySizeLimit)
    app.state.rate_limiter = RateLimiter()

    @app.exception_handler(AuthError)
    def _auth_error(_request, exc: AuthError):
        return JSONResponse({"detail": exc.code, **exc.extra}, status_code=exc.status)

    @app.exception_handler(UploadError)
    def _upload_error(_request, exc: UploadError):
        return JSONResponse({"detail": exc.code, **exc.extra}, status_code=exc.status)

    @app.exception_handler(RuleNotAvailable)
    def _rule_missing(_request, _exc):
        return JSONResponse({"detail": "ask_your_ca"}, status_code=422)

    api = APIRouter(prefix="/api/v1")
    api.include_router(routes_auth.router)
    api.include_router(routes_auth.me_router)
    api.include_router(routes_business.router)
    api.include_router(routes_months.router)
    api.include_router(routes_share.router)
    api.include_router(routes_ca.router)
    api.include_router(routes_whatsapp.router)

    @api.get("/health")
    def health():
        return {"status": "ok", "product": PRODUCT_NAME, "rules_version": app.state.rules.rules_version}

    @api.post("/internal/reminders/run")
    def reminders_run(request: Request, x_internal_secret: str = Header(default=""), db=Depends(get_db)):
        secret = request.app.state.settings.internal_secret
        if not secret:
            raise HTTPException(404, detail="not_found")
        if not constant_time_equal(x_internal_secret, secret):
            raise HTTPException(403, detail="forbidden")
        s = request.app.state
        return run_reminders(db, s.rules, s.email_backend, s.whatsapp, s.clock.today_ist(), s.clock.now_utc())

    app.include_router(api)
    app.include_router(routes_whatsapp.deeplink_router)
    app.include_router(routes_auth.demo_login_router)

    if (WEB_DIST / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            candidate = (WEB_DIST / path).resolve()
            if path and candidate.is_file() and WEB_DIST.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(WEB_DIST / "index.html")

    return app


def app_factory() -> FastAPI:  # uvicorn gst.api.app:app_factory --factory
    return create_app()
