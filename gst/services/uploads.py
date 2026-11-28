"""Storing uploads (encrypted) and turning them into model objects."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from sqlalchemy import select

from gst.db.models import ColumnMapping, Month, Upload
from gst.model import Gstr2b
from gst.parsers.columns import SYNONYMS, MappingProposal, propose_mapping, validate_mapping
from gst.parsers.registers import RegisterParseResult, parse_register
from gst.parsers.tables import RawTable, TableReadError, read_table
from gst.security.crypto import FileCipher

REGISTER_KINDS = {"purchase_register": "purchase", "sales_register": "sales"}
UPLOAD_KINDS = (*REGISTER_KINDS, "gstr2b")
MAX_ISSUES_SHOWN = 20
SAMPLE_ROWS = 3


class UploadError(Exception):
    def __init__(self, code: str, status: int = 422, **extra):
        super().__init__(code)
        self.code, self.status, self.extra = code, status, extra


def _cell_text(value: Any) -> str:
    return "" if value is None else str(value)


def _summary(result: RegisterParseResult) -> Dict[str, Any]:
    return {
        "documents": len(result.documents),
        "error_count": len(result.errors),
        "warning_count": len(result.warnings),
        "skipped_blank_or_total": result.skipped_blank_or_total,
        "errors": [{"row": e.row, "message": e.message} for e in result.errors[:MAX_ISSUES_SHOWN]],
        "warnings": [{"row": w.row, "message": w.message} for w in result.warnings[:MAX_ISSUES_SHOWN]],
    }


def proposal_view(table: RawTable, proposal: MappingProposal, mapping: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    start = proposal.header_row + 1
    return {
        "headers": proposal.headers,
        "mapping": mapping if mapping is not None else proposal.mapping,
        "missing_required": proposal.missing_required,
        "fields": list(SYNONYMS),
        "sample_rows": [[_cell_text(c) for c in row] for row in table.rows[start:start + SAMPLE_ROWS]],
    }


@dataclass
class ParsedUpload:
    table: Optional[RawTable] = None
    proposal: Optional[MappingProposal] = None
    register: Optional[RegisterParseResult] = None
    gstr2b: Optional[Gstr2b] = None


def parse_content(kind: str, filename: str, content: bytes, mapping: Optional[Dict[str, int]] = None) -> ParsedUpload:
    if kind == "gstr2b":
        try:
            return ParsedUpload(gstr2b=Gstr2b.from_dict(json.loads(content.decode("utf-8-sig"))))
        except (ValueError, KeyError, TypeError) as exc:
            raise UploadError("gstr2b_unreadable", message=str(exc)[:200]) from exc
    try:
        table = read_table(filename, content)
        proposal = propose_mapping(table.rows, REGISTER_KINDS[kind])
    except (TableReadError, ValueError) as exc:
        raise UploadError("file_unreadable", message=str(exc)) from exc
    parsed = ParsedUpload(table=table, proposal=proposal)
    if mapping is not None:
        parsed.register = parse_register(table, proposal, mapping)
    return parsed


def store_upload(db, cipher: FileCipher, *, business_id: int, month: Month, kind: str, filename: str,
                 content: bytes, now, allow_test_2b: bool, max_bytes: int, remember_mapping: bool = True) -> Upload:
    if kind not in UPLOAD_KINDS:
        raise UploadError("unknown_kind")
    if kind == "gstr2b" and not allow_test_2b:
        raise UploadError("gstr2b_coming_soon")
    if not content:
        raise UploadError("empty_file")
    if len(content) > max_bytes:
        raise UploadError("file_too_large", 413, max_bytes=max_bytes)
    filename = (filename or "upload").replace("\\", "/").split("/")[-1][:200]

    parsed = parse_content(kind, filename, content)
    upload = Upload(
        business_id=business_id, month_id=month.id, kind=kind, filename=filename, size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(), content_encrypted=cipher.encrypt(content), created_at=now,
        status="needs_mapping",
    )
    if parsed.gstr2b is not None:
        upload.status = "ready"
        upload.parse_summary = {"documents": len(parsed.gstr2b.documents), "error_count": 0, "warning_count": 0}
    else:
        upload.header_fingerprint = parsed.proposal.fingerprint
        saved = db.execute(select(ColumnMapping).where(
            ColumnMapping.business_id == business_id, ColumnMapping.kind == kind,
            ColumnMapping.fingerprint == parsed.proposal.fingerprint,
        )).scalars().first() if remember_mapping else None
        if saved and not validate_mapping(REGISTER_KINDS[kind], saved.mapping, len(parsed.proposal.headers)):
            result = parse_register(parsed.table, parsed.proposal, saved.mapping)
            upload.mapping, upload.parse_summary, upload.status = saved.mapping, _summary(result), "ready"

    # One file per kind per month: a new upload replaces the old one.
    for old in db.execute(select(Upload).where(Upload.month_id == month.id, Upload.kind == kind)).scalars():
        db.delete(old)
    db.add(upload)
    db.flush()
    return upload


def confirm_mapping(db, cipher: FileCipher, upload: Upload, mapping: Dict[str, int], now, remember: bool = True) -> Upload:
    if upload.kind not in REGISTER_KINDS:
        raise UploadError("mapping_not_needed")
    try:
        mapping = {str(k): int(v) for k, v in mapping.items() if v is not None and int(v) >= 0}
    except (TypeError, ValueError) as exc:
        raise UploadError("invalid_mapping", problems=["Column numbers must be whole numbers"]) from exc
    parsed = parse_content(upload.kind, upload.filename, cipher.decrypt(upload.content_encrypted))
    problems = validate_mapping(REGISTER_KINDS[upload.kind], mapping, len(parsed.proposal.headers))
    if problems:
        raise UploadError("invalid_mapping", problems=problems)
    result = parse_register(parsed.table, parsed.proposal, mapping)
    upload.mapping, upload.parse_summary, upload.status = mapping, _summary(result), "ready"
    if remember:
        row = db.execute(select(ColumnMapping).where(
            ColumnMapping.business_id == upload.business_id, ColumnMapping.kind == upload.kind,
            ColumnMapping.fingerprint == upload.header_fingerprint,
        )).scalars().first()
        if row is None:
            db.add(ColumnMapping(business_id=upload.business_id, kind=upload.kind, fingerprint=upload.header_fingerprint,
                                 mapping=mapping, updated_at=now))
        else:
            row.mapping, row.updated_at = mapping, now
    return upload


def upload_view(cipher: FileCipher, upload: Upload, include_proposal: bool = True) -> Dict[str, Any]:
    view: Dict[str, Any] = {
        "id": upload.id, "kind": upload.kind, "filename": upload.filename, "size_bytes": upload.size_bytes,
        "status": upload.status, "summary": upload.parse_summary,
    }
    if include_proposal and upload.kind in REGISTER_KINDS:
        parsed = parse_content(upload.kind, upload.filename, cipher.decrypt(upload.content_encrypted))
        view["proposal"] = proposal_view(parsed.table, parsed.proposal, upload.mapping)
    return view


def load_documents(cipher: FileCipher, upload: Upload) -> ParsedUpload:
    """Decrypt and parse a ready upload for the checks."""
    return parse_content(upload.kind, upload.filename, cipher.decrypt(upload.content_encrypted),
                         upload.mapping if upload.kind in REGISTER_KINDS else None)


def uploads_for_month(db, month_id: int) -> List[Upload]:
    return list(db.execute(select(Upload).where(Upload.month_id == month_id).order_by(Upload.id)).scalars())
