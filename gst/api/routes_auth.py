"""Sign-in with an emailed code, sign-out, and who-am-I."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select

from gst.api.deps import SESSION_COOKIE, audit, client_ip, get_db, get_user, track
from gst.db.models import Business, CALink, Session, User
from gst.security.crypto import keyed_hash
from gst.services.auth import request_code, verify_code

router = APIRouter(prefix="/auth", tags=["auth"])


class CodeRequest(BaseModel):
    email: str


class CodeVerify(BaseModel):
    email: str
    code: str


@router.post("/otp/request")
def otp_request(body: CodeRequest, request: Request, db=Depends(get_db)):
    s = request.app.state
    request_code(db, s.settings, s.clock, s.email_backend, body.email, client_ip(request))
    return {"sent": True, "expires_in_minutes": s.settings.otp_ttl_minutes}


@router.post("/otp/verify")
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
