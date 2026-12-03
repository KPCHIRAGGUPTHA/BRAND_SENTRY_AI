"""Sign-in with an emailed code, sign-out, and who-am-I."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select

from gst.api.deps import SESSION_COOKIE, audit, client_ip, get_db, get_user, track
from gst.db.models import Business, CALink, Session, User
from gst.security.crypto import keyed_hash
from gst.services.auth import request_code, verify_code

from gst.api.security import rate_limit  # noqa: E402

router = APIRouter(prefix="/auth", tags=["auth"])


class CodeRequest(BaseModel):
    email: str


class CodeVerify(BaseModel):
    email: str
    code: str


@router.post("/otp/request", dependencies=[rate_limit("otp_request_ip_burst", 60, "ip")])
def otp_request(body: CodeRequest, request: Request, db=Depends(get_db)):
    s = request.app.state
    request_code(db, s.settings, s.clock, s.email_backend, body.email, client_ip(request))
    return {"sent": True, "expires_in_minutes": s.settings.otp_ttl_minutes}


@router.post("/otp/verify", dependencies=[rate_limit("otp_verify_ip_burst", 120, "ip")])
def otp_verify(body: CodeVerify, request: Request, response: Response, db=Depends(get_db)):
    s = request.app.state
    result = verify_code(db, s.settings, s.clock, body.email, body.code, client_ip(request))
    now = s.clock.now_utc()
    if result.new_user:
        track(db, "signup", result.user.id, None, now)
    audit(db, request, "login", result.user.id, None)
    db.commit()
    response.set_cookie(
        SESSION_COOKIE, result.token, max_age=s.settings.session_days * 86400, httponly=True,
        secure=s.settings.cookie_secure, samesite="lax", path="/",
    )
    return me_view(db, result.user)


@router.post("/logout")
def logout(request: Request, response: Response, user: User = Depends(get_user), db=Depends(get_db)):
    s = request.app.state
    token = request.cookies.get(SESSION_COOKIE, "")
    row = db.execute(select(Session).where(Session.token_hash == keyed_hash(s.settings.secret_key, "session", token))).scalars().first()
    if row:
        row.revoked_at = s.clock.now_utc()
    audit(db, request, "logout", user.id, None)
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"signed_out": True}


def me_view(db, user: User):
    businesses = db.execute(select(Business).where(Business.owner_user_id == user.id)).scalars().all()
    real = next((b for b in businesses if not b.is_demo), None)
    return {
        "email": user.email,
        "locale": user.locale,
        "business": {"id": real.id, "name": real.name} if real else None,
        "has_demo": any(b.is_demo for b in businesses),
        "ca_clients": db.execute(select(func.count()).select_from(CALink).where(
            CALink.ca_user_id == user.id, CALink.status == "active")).scalar_one(),
    }


me_router = APIRouter(tags=["auth"])


@me_router.get("/me")
def me(user: User = Depends(get_user), db=Depends(get_db)):
    return me_view(db, user)


class DeleteIn(BaseModel):
    confirm: str


@me_router.delete("/me", dependencies=[rate_limit("account_delete", 5, "session")])
def delete_me(body: DeleteIn, request: Request, response: Response, user: User = Depends(get_user), db=Depends(get_db)):
    """Delete all my data. The body must say exactly 'DELETE' (the UI asks the person to type it)."""
    from gst.services.account import delete_account

    if user.role == "demo":
        raise HTTPException(403, detail="demo_read_only")
    if body.confirm != "DELETE":
        raise HTTPException(422, detail="confirmation_required")
    counts = delete_account(db, user, request.app.state.clock.now_utc())
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"deleted": True, "counts": counts}


demo_login_router = APIRouter(include_in_schema=False)


@demo_login_router.get("/demo-login/{token}", dependencies=[rate_limit("demo_login", 30, "ip")])
def demo_login(token: str, request: Request, db=Depends(get_db)):
    """Shareable link that signs a visitor into the shared, read-only demo account (no real data)."""
    from fastapi.responses import RedirectResponse

    from gst.security.crypto import constant_time_equal
    from gst.services.auth import create_session
    from gst.services.seed_demo import DEMO_EMAIL

    s = request.app.state
    if not s.settings.demo_login_token or not constant_time_equal(token, s.settings.demo_login_token):
        raise HTTPException(404, detail="not_found")
    user = db.execute(select(User).where(User.email == DEMO_EMAIL, User.role == "demo")).scalars().first()
    if user is None:
        raise HTTPException(404, detail="not_found")
    session_token = create_session(db, s.settings, user, s.clock.now_utc())
    track(db, "demo_login", user.id, None, s.clock.now_utc())
    db.commit()
    redirect = RedirectResponse("/#/board", status_code=302)
    redirect.set_cookie(SESSION_COOKIE, session_token, max_age=86400, httponly=True,
                        secure=s.settings.cookie_secure, samesite="lax", path="/")
    return redirect
