"""Monthly board, month detail, filing toggles, figures, uploads, checks, demo."""
from __future__ import annotations

from datetime import date
from typing import Dict, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel
from sqlalchemy import select

from gst.api.deps import audit, get_business, get_db, get_user, require_owner, track
from gst.explain.explainer import explain_report
from gst.services.report_view import build_view
from gst.text.findings import return_line
from gst.db.models import Business, Upload, User
from gst.rules import Period, ReturnType
from gst.services import demo as demo_service
from gst.services.months import (
    board,
    current_due_period,
    get_month,
    latest_run,
    overrides,
    parse_figures,
    read_figures,
    write_figures,
    return_statuses,
    run_month_checks,
)
from gst.services.uploads import confirm_mapping, store_upload, upload_view, uploads_for_month

from gst.api.security import rate_limit  # noqa: E402

router = APIRouter(tags=["months"])


def _period(request: Request, value: str) -> Period:
    try:
        p = Period.parse(value)
    except ValueError:
        raise HTTPException(422, detail="invalid_period")
    if p > current_due_period(request.app.state.clock.today_ist()).next():
        raise HTTPException(422, detail="future_period")
    return p


def report_view(run, locale: str = "en") -> Optional[dict]:
    return build_view(run, locale)


def explainer_for(request: Request, business: Business):
    s = request.app.state
    rewriter = s.rewriter if business.explanations_enabled else None
    return lambda report: explain_report(report, s.corpus, rewriter)


@router.get("/months")
def list_months(request: Request, business: Business = Depends(get_business), db=Depends(get_db)):
    s = request.app.state
    return {"business": {"name": business.name, "is_demo": business.is_demo},
            "today": s.clock.today_ist().isoformat(),
            "months": board(db, s.rules, business, s.clock.today_ist())}


@router.get("/months/{period}")
def month_detail(period: str, request: Request, business: Business = Depends(get_business), db=Depends(get_db)):
    s = request.app.state
    p = _period(request, period)
    month = get_month(db, business, p)
    return {
        "period": str(p),
        "is_demo": business.is_demo,
        "returns": return_statuses(s.rules, business, p, month, s.clock.today_ist(), overrides(db)),
        "figures": dict(zip(("gstr3b", "gstr1"), read_figures(month, s.cipher))),
        "uploads": [upload_view(s.cipher, u, include_proposal=False) for u in (uploads_for_month(db, month.id) if month else [])],
        "report": report_view(latest_run(db, month)),
        "allow_test_2b": s.settings.allow_test_2b,
        "role": request.state.role,
        "business_name": business.name,
    }


class FiledIn(BaseModel):
    filed: bool
    filed_on: Optional[date] = None
    is_nil: Optional[bool] = None


@router.patch("/months/{period}/returns/{return_type}")
def set_filed(period: str, return_type: str, body: FiledIn, request: Request, business: Business = Depends(get_business),
              user: User = Depends(get_user), db=Depends(get_db)):
    s = request.app.state
    p = _period(request, period)
    try:
        rtype = ReturnType(return_type.upper())
    except ValueError:
        raise HTTPException(422, detail="invalid_return_type")
    today = s.clock.today_ist()
    month = get_month(db, business, p, create=True, now=s.clock.now_utc())
    prefix = rtype.value.lower()
    if body.filed:
        filed_on = body.filed_on or today
        if filed_on > today:
            raise HTTPException(422, detail="filed_date_in_future")
        if filed_on < p.next().day(1):
            raise HTTPException(422, detail="filed_before_period_ended")
        setattr(month, f"{prefix}_filed_on", filed_on)
    else:
        setattr(month, f"{prefix}_filed_on", None)
    if body.is_nil is not None:
        setattr(month, f"{prefix}_is_nil", body.is_nil)
    month.updated_at = s.clock.now_utc()
    audit(db, request, "mark_filed" if body.filed else "mark_unfiled", user.id, business.id, f"{p}:{rtype.value}")
    db.commit()
    return {"returns": return_statuses(s.rules, business, p, month, today, overrides(db))}


class FiguresIn(BaseModel):
    gstr3b: Optional[Dict[str, Dict[str, object]]] = None
    gstr1: Optional[Dict[str, object]] = None


@router.put("/months/{period}/figures", dependencies=[rate_limit("figures", 60, "session")])
def put_figures(period: str, body: FiguresIn, request: Request, business: Business = Depends(get_business),
                user: User = Depends(get_user), db=Depends(get_db)):
    require_owner(request, allow_demo_account=False)
    s = request.app.state
    p = _period(request, period)
    try:
        parse_figures(body.gstr3b, body.gstr1)
    except ValueError as exc:
        raise HTTPException(422, detail="invalid_figures", headers=None) from exc
    month = get_month(db, business, p, create=True, now=s.clock.now_utc())
    write_figures(month, s.cipher, body.gstr3b, body.gstr1)
    month.updated_at = s.clock.now_utc()
    audit(db, request, "figures_update", user.id, business.id, str(p))
    db.commit()
    return {"figures": {"gstr3b": body.gstr3b, "gstr1": body.gstr1}}


@router.post("/months/{period}/uploads", dependencies=[rate_limit("upload", 30, "session")])
async def upload_file(period: str, request: Request, kind: str = Form(...), file: UploadFile = File(...),
                      business: Business = Depends(get_business), user: User = Depends(get_user), db=Depends(get_db)):
    require_owner(request, allow_demo_account=False)
    s = request.app.state
    p = _period(request, period)
    content = await file.read(s.settings.max_upload_bytes + 1)
    now = s.clock.now_utc()
    month = get_month(db, business, p, create=True, now=now)
    upload = store_upload(db, s.cipher, business_id=business.id, month=month, kind=kind, filename=file.filename,
                          content=content, now=now, allow_test_2b=s.settings.allow_test_2b,
                          max_bytes=s.settings.max_upload_bytes)
    track(db, "upload", user.id, business.id, now, kind=kind, status=upload.status)
    audit(db, request, "upload", user.id, business.id, f"{p}:{kind}")
    db.commit()
    return upload_view(s.cipher, upload)


def _owned_upload(db, business: Business, upload_id: int) -> Upload:
    upload = db.execute(select(Upload).where(Upload.id == upload_id, Upload.business_id == business.id)).scalars().first()
    if upload is None:
        raise HTTPException(404, detail="not_found")
    return upload


@router.get("/uploads/{upload_id}")
def get_upload(upload_id: int, request: Request, business: Business = Depends(get_business), db=Depends(get_db)):
    return upload_view(request.app.state.cipher, _owned_upload(db, business, upload_id))


class MappingIn(BaseModel):
    mapping: Dict[str, Optional[int]]


@router.post("/uploads/{upload_id}/mapping", dependencies=[rate_limit("mapping", 60, "session")])
def set_mapping(upload_id: int, body: MappingIn, request: Request, business: Business = Depends(get_business),
                user: User = Depends(get_user), db=Depends(get_db)):
    require_owner(request, allow_demo_account=False)
    s = request.app.state
    upload = confirm_mapping(db, s.cipher, _owned_upload(db, business, upload_id), body.mapping, s.clock.now_utc(),
                             remember=not business.is_demo)
    audit(db, request, "mapping_confirm", user.id, business.id, str(upload_id))
    db.commit()
    return upload_view(s.cipher, upload)


@router.delete("/uploads/{upload_id}", dependencies=[rate_limit("upload_delete", 60, "session")])
def delete_upload(upload_id: int, request: Request, business: Business = Depends(get_business),
                  user: User = Depends(get_user), db=Depends(get_db)):
    require_owner(request, allow_demo_account=False)
    db.delete(_owned_upload(db, business, upload_id))
    audit(db, request, "upload_delete", user.id, business.id, str(upload_id))
    db.commit()
    return {"deleted": True}


@router.post("/months/{period}/check", dependencies=[rate_limit("check", 60, "session")])
def run_check(period: str, request: Request, business: Business = Depends(get_business),
              user: User = Depends(get_user), db=Depends(get_db)):
    require_owner(request)
    s = request.app.state
    p = _period(request, period)
    now = s.clock.now_utc()
    month = get_month(db, business, p, create=True, now=now)
    pending = [u.kind for u in uploads_for_month(db, month.id) if u.status != "ready"]
    if pending:
        raise HTTPException(409, detail="uploads_need_mapping")
    run = run_month_checks(db, s.rules, s.cipher, business, month, s.clock.today_ist(), now,
                           explain_fn=explainer_for(request, business))
    track(db, "check_run", user.id, business.id, now, overall=run.overall, demo=business.is_demo)
    if not business.is_demo:
        notify_report_ready(request, db, business, user, run, p, now)
    audit(db, request, "check_run", user.id, business.id, str(p))
    db.commit()
    return report_view(run)


@router.get("/months/{period}/report")
def get_report(period: str, request: Request, business: Business = Depends(get_business),
               user: User = Depends(get_user), db=Depends(get_db)):
    p = _period(request, period)
    run = latest_run(db, get_month(db, business, p))
    if run is None:
        raise HTTPException(404, detail="no_report")
    track(db, "report_viewed", user.id, business.id, request.app.state.clock.now_utc(), demo=business.is_demo)
    audit(db, request, "report_view", user.id, business.id, str(p))
    db.commit()
    return report_view(run)


@router.post("/demo", dependencies=[rate_limit("demo", 20, "session")])
def load_demo(request: Request, user: User = Depends(get_user), db=Depends(get_db)):
    s = request.app.state
    now = s.clock.now_utc()
    business, month, run = demo_service.load_demo(db, s.rules, s.cipher, user, s.clock.today_ist(), now,
                                                  s.settings.max_upload_bytes,
                                                  explain_fn=lambda report: explain_report(report, s.corpus, None))
    track(db, "demo_loaded", user.id, business.id, now)
    audit(db, request, "demo_load", user.id, business.id)
    db.commit()
    return {"period": month.period, "report": report_view(run)}


@router.delete("/demo")
def remove_demo(request: Request, user: User = Depends(get_user), db=Depends(get_db)):
    business = demo_service.demo_business(db, user)
    if business is not None:
        db.delete(business)
        audit(db, request, "demo_remove", user.id, None)
        db.commit()
    return {"removed": business is not None}


def notify_report_ready(request: Request, db, business: Business, user: User, run, period: Period, now) -> None:
    """WhatsApp 'report ready' with an Open-report button, at most once per month per day. No email fallback:
    the owner is already looking at the report in the app (DECISIONS D54)."""
    from gst.text.format import period_label

    s = request.app.state
    ref = f"report:{business.id}:{period}:{s.clock.today_ist().isoformat()}"
    if s.whatsapp.already_sent(db, ref):
        return
    summary = build_view(run)["summary"]
    s.whatsapp.send_template(db, user, business.id, "report_ready",
                             [business.name, period_label(period), str(summary["red"]), str(summary["yellow"])],
                             now, button_suffix=str(period), ref=ref)
