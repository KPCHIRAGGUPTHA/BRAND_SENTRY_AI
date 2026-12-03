"""Send-to-CA: PDF / Excel / ZIP downloads, and expiring read-only share links."""
from __future__ import annotations

from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from gst.api.deps import audit, get_business, get_db, get_user, require_owner, track
from gst.branding import DISCLAIMER, PRODUCT_NAME
from gst.bundle.excel import render_xlsx
from gst.bundle.pdf import render_pdf
from gst.bundle.zipper import render_zip
from gst.db.models import Business, CheckRun, ShareLink, User
from gst.model.gstin import mask_gstin
from gst.rules import Period
from gst.security.crypto import keyed_hash, new_token
from gst.services.months import get_month, latest_run, read_figures
from gst.services.report_view import build_view
from gst.services.uploads import uploads_for_month
from gst.text.format import period_label

from gst.api.security import rate_limit  # noqa: E402

router = APIRouter(tags=["share"])


def _latest(db, business: Business, period: str) -> CheckRun:
    try:
        p = Period.parse(period)
    except ValueError:
        raise HTTPException(422, detail="invalid_period")
    run = latest_run(db, get_month(db, business, p))
    if run is None:
        raise HTTPException(404, detail="no_report")
    return run


def _files(request: Request, business: Business, run: CheckRun, shared: bool = False):
    """shared=True (reached through a share link): the business GSTIN is masked and kept out of file names."""
    view = build_view(run)
    label = period_label(Period.parse(view["period"]))
    stamp = request.app.state.clock.now_utc().strftime("%d-%m-%Y %H:%M UTC")
    gstin = mask_gstin(business.gstin) if shared else business.gstin
    pdf = render_pdf(view, business_name=business.name, gstin=gstin, period_label=label, generated_at=stamp)
    xlsx = render_xlsx(view, business_name=business.name, gstin=gstin, period_label=label)
    stem = f"gst-check-{view['period']}" if shared else f"{business.gstin}-{view['period']}"
    return view, pdf, xlsx, stem


def _download(content: bytes, media: str, filename: str) -> Response:
    return Response(content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"',
                                                         "Cache-Control": "no-store"})


PDF, XLSX, ZIP = "application/pdf", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/zip"


@router.get("/months/{period}/report.pdf")
def report_pdf(period: str, request: Request, business: Business = Depends(get_business), user: User = Depends(get_user), db=Depends(get_db)):
    run = _latest(db, business, period)
    _, pdf, _, stem = _files(request, business, run)
    audit(db, request, "download_pdf", user.id, business.id, period)
    db.commit()
    return _download(pdf, PDF, f"{stem}-summary.pdf")


@router.get("/months/{period}/report.xlsx")
def report_xlsx(period: str, request: Request, business: Business = Depends(get_business), user: User = Depends(get_user), db=Depends(get_db)):
    run = _latest(db, business, period)
    _, _, xlsx, stem = _files(request, business, run)
    audit(db, request, "download_xlsx", user.id, business.id, period)
    db.commit()
    return _download(xlsx, XLSX, f"{stem}-findings.xlsx")


@router.get("/months/{period}/bundle.zip", dependencies=[rate_limit("zip", 30, "session")])
def bundle_zip(period: str, request: Request, business: Business = Depends(get_business), user: User = Depends(get_user), db=Depends(get_db)):
    """Full bundle including the original uploads. Owner or linked CA only (never via a share link)."""
    s = request.app.state
    run = _latest(db, business, period)
    view, pdf, xlsx, stem = _files(request, business, run)
    month = get_month(db, business, Period.parse(period))
    uploads = [(u.kind, u.filename, s.cipher.decrypt(u.content_encrypted)) for u in uploads_for_month(db, month.id)]
    readme = (f"{PRODUCT_NAME} bundle for {business.name} (GSTIN {business.gstin}), {period_label(Period.parse(period))}.\n"
              f"summary.pdf: what we found. findings.xlsx: every invoice, one sheet per check. uploads/: the files the owner gave us.\n"
              f"{DISCLAIMER}\n")
    content = render_zip(pdf=pdf, xlsx=xlsx, view=view, uploads=uploads,
                         figures=dict(zip(("gstr3b", "gstr1"), read_figures(month, s.cipher))), readme=readme, stem=stem)
    track(db, "bundle_sent", user.id, business.id, s.clock.now_utc(), channel="zip", role=request.state.role)
    audit(db, request, "download_zip", user.id, business.id, period)
    db.commit()
    return _download(content, ZIP, f"{stem}-for-CA.zip")


class ShareIn(BaseModel):
    days: Optional[int] = Field(default=None, ge=1, le=30)


def _link_view(link: ShareLink, token: Optional[str] = None) -> dict:
    out = {"id": link.id, "expires_at": link.expires_at.isoformat() + "Z", "views": link.views,
           "revoked": link.revoked_at is not None}
    if token:
        out["token"], out["path"] = token, f"/#/s/{token}"
    return out


@router.post("/months/{period}/share", dependencies=[rate_limit("share_create", 20, "session")])
def create_share(period: str, body: ShareIn, request: Request, business: Business = Depends(get_business),
                 user: User = Depends(get_user), db=Depends(get_db)):
    require_owner(request)
    s = request.app.state
    run = _latest(db, business, period)
    token, now = new_token(), s.clock.now_utc()
    link = ShareLink(business_id=business.id, check_run_id=run.id, token_hash=keyed_hash(s.settings.secret_key, "share", token),
                     created_by=user.id, created_at=now, expires_at=now + timedelta(days=body.days or s.settings.share_link_days))
    db.add(link)
    db.flush()
    track(db, "bundle_sent", user.id, business.id, now, channel="link")
    audit(db, request, "share_create", user.id, business.id, f"{period}:{link.id}")
    db.commit()
    view = _link_view(link, token)
    view["url"] = s.settings.public_base_url + view["path"]
    return view


@router.get("/months/{period}/share-links")
def list_shares(period: str, request: Request, business: Business = Depends(get_business), db=Depends(get_db)):
    require_owner(request)
    month = get_month(db, business, Period.parse(period))
    if month is None:
        return {"links": []}
    runs = select(CheckRun.id).where(CheckRun.month_id == month.id)
    links = db.execute(select(ShareLink).where(ShareLink.business_id == business.id, ShareLink.check_run_id.in_(runs))
                       .order_by(ShareLink.id.desc())).scalars()
    return {"links": [_link_view(l) for l in links]}


@router.delete("/share-links/{link_id}")
def revoke_share(link_id: int, request: Request, business: Business = Depends(get_business), user: User = Depends(get_user), db=Depends(get_db)):
    require_owner(request)
    link = db.execute(select(ShareLink).where(ShareLink.id == link_id, ShareLink.business_id == business.id)).scalars().first()
    if link is None:
        raise HTTPException(404, detail="not_found")
    link.revoked_at = request.app.state.clock.now_utc()
    audit(db, request, "share_revoke", user.id, business.id, str(link_id))
    db.commit()
    return {"revoked": True}


# --- public, token-only ---------------------------------------------------------------------------------------

def _shared(request: Request, db, token: str):
    s = request.app.state
    link = db.execute(select(ShareLink).where(ShareLink.token_hash == keyed_hash(s.settings.secret_key, "share", token))).scalars().first()
    if link is None:
        raise HTTPException(404, detail="not_found")
    if link.revoked_at is not None or link.expires_at < s.clock.now_utc():
        raise HTTPException(410, detail="link_expired")
    link.views += 1
    business, run = db.get(Business, link.business_id), db.get(CheckRun, link.check_run_id)
    audit(db, request, "share_view", None, business.id, str(link.id))
    db.commit()
    return link, business, run


@router.get("/share/{token}", dependencies=[rate_limit("share_view", 120, "ip")])
def shared_report(token: str, request: Request, db=Depends(get_db)):
    link, business, run = _shared(request, db, token)
    return {"business_name": business.name, "gstin": mask_gstin(business.gstin), "expires_at": link.expires_at.isoformat() + "Z",
            "report": build_view(run)}


@router.get("/share/{token}/report.pdf", dependencies=[rate_limit("share_view", 120, "ip")])
def shared_pdf(token: str, request: Request, db=Depends(get_db)):
    _, business, run = _shared(request, db, token)
    _, pdf, _, stem = _files(request, business, run, shared=True)
    return _download(pdf, PDF, f"{stem}-summary.pdf")


@router.get("/share/{token}/report.xlsx", dependencies=[rate_limit("share_view", 120, "ip")])
def shared_xlsx(token: str, request: Request, db=Depends(get_db)):
    _, business, run = _shared(request, db, token)
    _, _, xlsx, stem = _files(request, business, run, shared=True)
    return _download(xlsx, XLSX, f"{stem}-findings.xlsx")
