"""WhatsApp: the signed Meta webhook, the user's own number + consent, and the /r/<period> deep link."""
from __future__ import annotations

import json
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from pydantic import BaseModel

from gst.api.deps import audit, get_db, get_user
from gst.db.models import User
from gst.notify.whatsapp import PhoneError, mask_phone, normalize_phone, opted_in
from gst.notify.whatsapp_webhook import process_payload, verify_signature
from gst.security.crypto import constant_time_equal

from gst.api.security import rate_limit  # noqa: E402

router = APIRouter(tags=["whatsapp"])


@router.get("/webhooks/whatsapp", include_in_schema=False)
def webhook_verify(request: Request, mode: str = Query("", alias="hub.mode"), token: str = Query("", alias="hub.verify_token"),
                   challenge: str = Query("", alias="hub.challenge")):
    """Meta's one-time subscription check: echo hub.challenge if the verify token matches."""
    expected = request.app.state.settings.wa_verify_token
    if mode == "subscribe" and expected and constant_time_equal(token, expected):
        return PlainTextResponse(challenge)
    raise HTTPException(403, detail="forbidden")


@router.post("/webhooks/whatsapp", include_in_schema=False)
async def webhook_receive(request: Request, db=Depends(get_db)):
    s = request.app.state
    if not s.settings.wa_app_secret:
        raise HTTPException(503, detail="whatsapp_not_configured")
    raw = await request.body()
    if not verify_signature(s.settings.wa_app_secret, raw, request.headers.get("x-hub-signature-256")):
        raise HTTPException(401, detail="bad_signature")
    try:
        payload = json.loads(raw)
    except ValueError:
        raise HTTPException(400, detail="bad_json")
    if payload.get("object") != "whatsapp_business_account":
        return {"ignored": True}
    return process_payload(db, payload, s.whatsapp, s.clock.now_utc())


class WhatsAppIn(BaseModel):
    phone: Optional[str] = None
    opt_in: bool
    consent: bool = False  # the explicit checkbox; required to opt in


def whatsapp_view(request: Request, user: User) -> dict:
    t = request.app.state.whatsapp.templates
    return {
        "phone": mask_phone(user.wa_phone), "has_phone": bool(user.wa_phone), "opted_in": opted_in(user),
        "opted_in_at": user.wa_opt_in_at.isoformat() + "Z" if opted_in(user) else None,
        "consent_text": t.consent_text(user.locale), "consent_version": t.consent_version,
        "mode": request.app.state.whatsapp.mode,
    }


def apply_whatsapp(request: Request, db, user: User, phone: Optional[str], opt_in: bool, consent: bool) -> None:
    s = request.app.state
    now = s.clock.now_utc()
    if opt_in:
        if not consent:
            raise HTTPException(422, detail="consent_required")
        try:
            number = normalize_phone(phone) if phone else user.wa_phone
        except PhoneError:
            raise HTTPException(422, detail="invalid_phone")
        if not number:
            raise HTTPException(422, detail="invalid_phone")
        user.wa_phone, user.wa_opt_in_at, user.wa_opt_out_at = number, now, None
        user.wa_consent_version = s.whatsapp.templates.consent_version
        audit(db, request, "whatsapp_opt_in", user.id, None, f"v{user.wa_consent_version}")
    else:
        user.wa_opt_out_at = now
        audit(db, request, "whatsapp_opt_out", user.id, None, "settings")


@router.get("/me/whatsapp")
def get_whatsapp(request: Request, user: User = Depends(get_user)):
    return whatsapp_view(request, user)


@router.put("/me/whatsapp", dependencies=[rate_limit("whatsapp_settings", 10, "session")])
def put_whatsapp(body: WhatsAppIn, request: Request, user: User = Depends(get_user), db=Depends(get_db)):
    if user.role == "demo":
        raise HTTPException(403, detail="demo_read_only")
    apply_whatsapp(request, db, user, body.phone, body.opt_in, body.consent)
    db.commit()
    return whatsapp_view(request, user)


deeplink_router = APIRouter(include_in_schema=False)


@deeplink_router.get("/r/{period}")
def report_deeplink(period: str):
    """Target of the WhatsApp 'Open report' button. Reveals nothing; the app asks the user to sign in."""
    if not re.fullmatch(r"\d{4}-\d{2}", period):
        raise HTTPException(404)
    return RedirectResponse(f"/#/month/{period}", status_code=302)
