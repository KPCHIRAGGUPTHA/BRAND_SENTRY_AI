"""The report as people see it: engine output + sentences + cited explanations + counts."""
from __future__ import annotations

import copy
from typing import Any, Dict, Optional

from gst.branding import DISCLAIMER
from gst.db.models import CheckRun
from gst.text.findings import not_checked_line, sentence, summary_counts


def build_view(run: Optional[CheckRun], locale: str = "en") -> Optional[Dict[str, Any]]:
    if run is None:
        return None
    report = copy.deepcopy(run.report)
    explanations = report.pop("explanations", None) or [None] * len(report["findings"])
    for f, e in zip(report["findings"], explanations):
        f["text"] = sentence(f, locale)
        f["explanation"] = e
    for n in report["not_checked"]:
        n["text"] = not_checked_line(n, locale)
    report.update(
        run_id=run.id, run_at=run.run_at.isoformat() + "Z", disclaimer=DISCLAIMER,
        llm_used=any(e and e.get("source") == "llm" for e in explanations),
        summary=summary_counts(report),
    )
    return report
