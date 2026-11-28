"""The 'Send to CA' ZIP: PDF summary + Excel workbook + report JSON + the original uploads + typed figures."""
from __future__ import annotations

import io
import json
import zipfile
from typing import Any, Dict, Iterable, Optional, Tuple


def render_zip(*, pdf: bytes, xlsx: bytes, view: Dict[str, Any], uploads: Iterable[Tuple[str, str, bytes]],
               figures: Optional[Dict[str, Any]], readme: str, stem: str) -> bytes:
    """uploads: (kind, filename, content) tuples, already decrypted."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{stem}-summary.pdf", pdf)
        z.writestr(f"{stem}-findings.xlsx", xlsx)
        z.writestr(f"{stem}-report.json", json.dumps(view, ensure_ascii=False, indent=2))
        for kind, filename, content in uploads:
            z.writestr(f"uploads/{kind}-{filename}", content)
        if figures and any(figures.values()):
            z.writestr("uploads/typed-figures.json", json.dumps(figures, ensure_ascii=False, indent=2))
        z.writestr("README.txt", readme)
    return buf.getvalue()
