"""Invite your CA (owner) and the CA's client list (CA). CA access to client data uses ?client=<id>."""
from __future__ import annotations

from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select, update

from gst.api.deps import audit, get_business, get_db, get_user, require_owner, track
from gst.branding import PRODUCT_NAME
from gst.checks.findings import worst
from gst.db.models import Business, CALink, User
from gst.notify.email import EmailMessage
from gst.rules import Light
from gst.security.crypto import keyed_hash, new_token
from gst.services.auth import AuthError, normalize_email
from gst.services.months import board

from gst.api.security import rate_limit  # noqa: E402

router = APIRouter(prefix="/ca", tags=["ca"])


class InviteIn(BaseModel):
    email: Optional[str] = None  # defaults to the CA email from onboarding


def _link_state(db, business: Business) -> dict:
    links = db.execute(select(CALink).where(CALink.business_id == business.id, CALink.status != "revoked")
                       .order_by(CALink.id.desc())).scalars().all()
    active = next((l for l in links if l.status == "active"), None)
    pending = next((l for l in links if l.status == "invited"), None)
    ca = db.get(User, active.ca_user_id) if active else None
    return {"active": {"email": ca.email, "since": active.accepted_at.isoformat() + "Z"} if active else None,
            "pending": {"email": pending.invite_email, "expires_at": pending.expires_at.isoformat() + "Z"} if pending else None}


@router.post("/invite", dependencies=[rate_limit("ca_invite", 10, "session")])
def invite(body: InviteIn, request: Request, business: Business = Depends(get_business), user: User = Depends(get_user), db=Depends(get_db)):
    require_owner(request, allow_demo_account=False)
    if business.is_demo:
        raise HTTPException(422, detail="not_for_demo")
    s = request.app.state
    try:
        email = normalize_email(body.email) if body.email else (business.ca_email or "")
    except AuthError:
        raise HTTPException(422, detail="invalid_email")
    now = s.clock.now_utc()
    db.execute(update(CALink).where(CALink.business_id == business.id, CALink.status == "invited").values(status="revoked"))
    token = new_token()
    db.add(CALink(business_id=business.id, invite_email=email, token_hash=keyed_hash(s.settings.secret_key, "ca", token),
                  status="invited", created_at=now, expires_at=now + timedelta(days=s.settings.ca_invite_days)))
    url = f"{s.settings.public_base_url}/#/ca/accept/{token}"
    if email:
        s.email_backend.send(EmailMessage(
            to=(email,),
            subject=f"{business.name} invited you to {PRODUCT_NAME}",
            body=(f"{business.name} (GSTIN {business.gstin}) uses {PRODUCT_NAME} to check GST data before filing, and "
                  f"would like you to see their monthly checks (read-only).\n\nOpen this link to accept: {url}\n\n"
                  f"The link works for {s.settings.ca_invite_days} days. You'll sign in with a code sent to your email.\n\n— {PRODUCT_NAME}"),
        ))
    track(db, "ca_invited", user.id, business.id, now, emailed=bool(email))
    audit(db, request, "ca_invite", user.id, business.id, email)
    db.commit()
    return {"url": url, "emailed_to": email or None, **_link_state(db, business)}


@router.get("/link")
def link_state(request: Request, business: Business = Depends(get_business), db=Depends(get_db)):
    require_owner(request)
    return _link_state(db, business)


@router.delete("/link")
def revoke(request: Request, business: Business = Depends(get_business), user: User = Depends(get_user), db=Depends(get_db)):
    require_owner(request, allow_demo_account=False)
    db.execute(update(CALink).where(CALink.business_id == business.id, CALink.status != "revoked").values(status="revoked"))
    audit(db, request, "ca_revoke", user.id, business.id)
    db.commit()
    return _link_state(db, business)


@router.post("/accept/{token}", dependencies=[rate_limit("ca_accept", 20, "ip")])
def accept(token: str, request: Request, user: User = Depends(get_user), db=Depends(get_db)):
    s = request.app.state
    link = db.execute(select(CALink).where(CALink.token_hash == keyed_hash(s.settings.secret_key, "ca", token))).scalars().first()
    if link is None or link.status != "invited" or link.expires_at < s.clock.now_utc():
        raise HTTPException(410, detail="invite_expired")
    business = db.get(Business, link.business_id)
    if business.owner_user_id == user.id:
        raise HTTPException(422, detail="cannot_invite_self")
    db.execute(update(CALink).where(CALink.business_id == business.id, CALink.status == "active").values(status="revoked"))
    link.status, link.ca_user_id, link.accepted_at = "active", user.id, s.clock.now_utc()
    audit(db, request, "ca_accept", user.id, business.id)
    db.commit()
    return {"business_id": business.id, "business_name": business.name}


@router.get("/clients")
def clients(request: Request, user: User = Depends(get_user), db=Depends(get_db)):
    s = request.app.state
    links = db.execute(select(CALink).where(CALink.ca_user_id == user.id, CALink.status == "active")).scalars().all()
    out = []
    for link in links:
        b = db.get(Business, link.business_id)
        months = board(db, s.rules, b, s.clock.today_ist())
        out.append({"business_id": b.id, "name": b.name, "gstin": b.gstin,
                    "light": worst(Light(m["light"]) for m in months).value if months else "green",
                    "months": months[:3]})
    return {"clients": sorted(out, key=lambda c: ({"red": 0, "yellow": 1, "green": 2}[c["light"]], c["name"]))}
