"""Onboarding, business profile, waitlist."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from gst.api.deps import audit, get_business, get_db, get_user, require_owner, track
from gst.db.models import Business, User, WaitlistEntry
from gst.model import is_valid_gstin, normalize_gstin
from gst.model.states import state_name
from gst.rules import TurnoverBand
from gst.services.auth import AuthError, normalize_email
from gst.services.months import current_due_period

from gst.api.security import rate_limit  # noqa: E402

router = APIRouter(tags=["business"])

BUSINESS_TYPES = ("retail", "manufacturer", "services", "restaurant", "other")
FREQUENCIES = ("monthly", "quarterly", "composition")


class BusinessIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    gstin: str
    business_type: str
    filing_frequency: str = "monthly"
    turnover_band: str
    ca_name: str = Field(default="", max_length=120)
    ca_email: str = ""
    ca_phone: str = Field(default="", max_length=20)
    wa_phone: str = Field(default="", max_length=20)   # owner's WhatsApp number
    wa_opt_in: bool = False                           # the explicit consent checkbox


class BusinessPatch(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    turnover_band: Optional[str] = None
    ca_name: Optional[str] = Field(default=None, max_length=120)
    ca_email: Optional[str] = None
    ca_phone: Optional[str] = Field(default=None, max_length=20)
    explanations_enabled: Optional[bool] = None


def business_view(b: Business):
    return {
        "id": b.id, "name": b.name, "gstin": b.gstin, "state_code": b.state_code, "state": state_name(b.state_code),
        "business_type": b.business_type, "turnover_band": b.turnover_band, "filing_frequency": b.filing_frequency,
        "ca_name": b.ca_name, "ca_email": b.ca_email, "ca_phone": b.ca_phone, "first_period": b.first_period,
        "is_demo": b.is_demo, "explanations_enabled": b.explanations_enabled,
    }


def _ca_email(value: str) -> str:
    if not value.strip():
        return ""
    try:
        return normalize_email(value)
    except AuthError:
        raise HTTPException(422, detail="invalid_ca_email")


def _band(value: str) -> str:
    try:
        return TurnoverBand(value).value
    except ValueError:
        raise HTTPException(422, detail="invalid_turnover_band")


@router.get("/gstin/check", dependencies=[rate_limit("gstin_check", 240, "ip")])
def gstin_check(gstin: str):
    """Live validation for the onboarding form (format + checksum; no external call)."""
    g = normalize_gstin(gstin)
    valid = is_valid_gstin(g)
    return {"gstin": g, "valid": valid, "state_code": g[:2] if valid else None, "state": state_name(g[:2]) if valid else None}


@router.post("/business", dependencies=[rate_limit("business_create", 10, "session")])
def create_business(body: BusinessIn, request: Request, user: User = Depends(get_user), db=Depends(get_db)):
    s = request.app.state
    if body.filing_frequency not in FREQUENCIES:
        raise HTTPException(422, detail="invalid_frequency")
    if body.filing_frequency != "monthly":
        raise HTTPException(422, detail="frequency_not_supported")  # UI offers the waitlist
    if body.business_type not in BUSINESS_TYPES:
        raise HTTPException(422, detail="invalid_business_type")
    gstin = normalize_gstin(body.gstin)
    if not is_valid_gstin(gstin) or not state_name(gstin[:2]):
        raise HTTPException(422, detail="invalid_gstin")
    existing = db.execute(select(Business).where(Business.owner_user_id == user.id, Business.is_demo.is_(False))).scalars().first()
    if existing:
        raise HTTPException(409, detail="business_exists")
    now = s.clock.now_utc()
    b = Business(
        owner_user_id=user.id, is_demo=False, name=body.name.strip(), gstin=gstin, state_code=gstin[:2],
        business_type=body.business_type, turnover_band=_band(body.turnover_band), filing_frequency="monthly",
        ca_name=body.ca_name.strip(), ca_email=_ca_email(body.ca_email), ca_phone=body.ca_phone.strip(),
        first_period=str(current_due_period(s.clock.today_ist())), created_at=now,
    )
    if body.wa_opt_in or body.wa_phone:
        from gst.api.routes_whatsapp import apply_whatsapp
        from gst.notify.whatsapp import PhoneError, normalize_phone

        if body.wa_opt_in:
            apply_whatsapp(request, db, user, body.wa_phone, True, True)
        else:  # number given without consent: keep it, send nothing
            try:
                user.wa_phone = normalize_phone(body.wa_phone)
            except PhoneError:
                raise HTTPException(422, detail="invalid_phone")
    db.add(b)
    db.flush()
    track(db, "onboarded", user.id, b.id, now, business_type=b.business_type, has_ca=bool(b.ca_email or b.ca_phone),
          whatsapp=bool(body.wa_opt_in))
    audit(db, request, "business_create", user.id, b.id)
    db.commit()
    return business_view(b)


@router.get("/business")
def get_business_profile(request: Request, business: Business = Depends(get_business)):
    return {**business_view(business), "role": request.state.role,
            "llm_available": request.app.state.rewriter is not None}


@router.patch("/business", dependencies=[rate_limit("business_update", 30, "session")])
def patch_business(body: BusinessPatch, request: Request, business: Business = Depends(get_business),
                   user: User = Depends(get_user), db=Depends(get_db)):
    require_owner(request, allow_demo_account=False)
    if body.name is not None:
        business.name = body.name.strip()
    if body.turnover_band is not None:
        business.turnover_band = _band(body.turnover_band)
    if body.ca_name is not None:
        business.ca_name = body.ca_name.strip()
    if body.ca_email is not None:
        business.ca_email = _ca_email(body.ca_email)
    if body.ca_phone is not None:
        business.ca_phone = body.ca_phone.strip()
    if body.explanations_enabled is not None:
        business.explanations_enabled = body.explanations_enabled
    audit(db, request, "business_update", user.id, business.id)
    db.commit()
    return business_view(business)


class WaitlistIn(BaseModel):
    email: str
    reason: str


@router.post("/waitlist", dependencies=[rate_limit("waitlist", 10, "ip")])
def join_waitlist(body: WaitlistIn, request: Request, db=Depends(get_db)):
    if body.reason not in ("quarterly", "composition"):
        raise HTTPException(422, detail="invalid_reason")
    db.add(WaitlistEntry(email=normalize_email(body.email), reason=body.reason, created_at=request.app.state.clock.now_utc()))
    db.commit()
    return {"joined": True}
