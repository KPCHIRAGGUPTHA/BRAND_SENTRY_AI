"""Request dependencies: DB session, signed-in user, the caller's business (real or demo)."""
from __future__ import annotations

from datetime import datetime
from typing import Iterator, Optional

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select

from gst.db.models import AuditLog, Business, CALink, Event, User
from gst.services.auth import user_for_token

SESSION_COOKIE = "ns_session"


def get_db(request: Request) -> Iterator:
    db = request.app.state.session_factory()
    try:
        yield db
    finally:
        db.close()


def client_ip(request: Request) -> str:
    if request.app.state.settings.is_production:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "unknown")[:64]


def get_user(request: Request, db=Depends(get_db)) -> User:
    state = request.app.state
    found = user_for_token(db, state.settings, state.clock, request.cookies.get(SESSION_COOKIE))
    if found is None:
        raise HTTPException(401, detail="not_signed_in")
    return found[0]


def get_business(request: Request, user: User = Depends(get_user), db=Depends(get_db)) -> Business:
    """The business this request acts on. Every business-owned query starts here.

    - default: the caller's own business (role "owner")
    - ?demo=1: the caller's demo shop (role "owner")
    - ?client=<id>: a client business, only through an ACTIVE CA link to the caller (role "ca", read-only
      except marking returns filed)
    """
    client = request.query_params.get("client")
    if client:
        try:
            client_id = int(client)
        except ValueError:
            raise HTTPException(404, detail="not_found")
        link = db.execute(select(CALink).where(
            CALink.business_id == client_id, CALink.ca_user_id == user.id, CALink.status == "active"
        )).scalars().first()
        if link is None:
            raise HTTPException(404, detail="not_found")
        request.state.role = "ca"
        return db.get(Business, client_id)
    demo = request.query_params.get("demo") in {"1", "true"}
    business = db.execute(select(Business).where(
        Business.owner_user_id == user.id, Business.is_demo.is_(demo)
    )).scalars().first()
    if business is None:
        raise HTTPException(404 if demo else 409, detail="demo_not_loaded" if demo else "onboarding_required")
    request.state.role = "owner"
    request.state.demo_account = user.role == "demo"
    return business


def require_owner(request: Request, allow_demo_account: bool = True) -> None:
    """Owner-only route. The shared demo account (role 'demo') may run checks and share links on its demo data,
    but not upload, edit figures, invite a CA or change settings (allow_demo_account=False)."""
    if getattr(request.state, "role", None) != "owner":
        raise HTTPException(403, detail="read_only")
    if not allow_demo_account and getattr(request.state, "demo_account", False):
        raise HTTPException(403, detail="demo_read_only")


def track(db, name: str, user_id: Optional[int], business_id: Optional[int], now: datetime, **props) -> None:
    db.add(Event(name=name, user_id=user_id, business_id=business_id, props=props or None, at=now))


def audit(db, request: Request, action: str, user_id: Optional[int], business_id: Optional[int], target: str = "") -> None:
    db.add(AuditLog(user_id=user_id, business_id=business_id, action=action, target=target[:120],
                    ip=client_ip(request), at=request.app.state.clock.now_utc()))
