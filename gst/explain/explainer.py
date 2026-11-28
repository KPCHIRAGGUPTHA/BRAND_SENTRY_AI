"""Cited, plain-language explanations for red/yellow findings.

Verdicts (reusing BrandSentry's three-way logic):
  SUPPORTED              the corpus holds a passage with every required phrase -> template explanation + exact citation
  CONTRADICTED           that passage says the provision was omitted/rescinded/substituted -> "Ask your CA", flagged
  INSUFFICIENT_EVIDENCE  no document or no matching passage -> "Ask your CA about this." (never made up)

The explanation only ever describes numbers already in the finding. An optional LLM may reword a SUPPORTED
explanation (and translate it); its output is rejected if it contains any number not in the input.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from gst.explain.corpus import Citation, Corpus
from gst.text.findings import sentence
from gst.text.i18n import t

SUPPORTED, CONTRADICTED, INSUFFICIENT = "SUPPORTED", "CONTRADICTED", "INSUFFICIENT_EVIDENCE"
_REPEAL = re.compile(r"\b(omitted|rescinded|deleted)\b", re.IGNORECASE)


@dataclass(frozen=True)
class ExplanationSpec:
    doc_id: str
    keywords: Tuple[str, ...]


# Which rule text supports the explanation for each finding. Phrases must appear verbatim (ignoring case and
# spacing) in one sentence/paragraph of the official text; if the wording differs, the finding falls back to
# "Ask your CA" rather than guessing. Codes not listed always fall back.
SPECS: Dict[str, ExplanationSpec] = {
    "C1_OUTWARD_GAP": ExplanationSpec("cgst_rule_88c", ("GSTR-1", "GSTR-3B", "DRC-01B")),
    "C2_EXCESS_ITC": ExplanationSpec("cgst_rule_88d", ("GSTR-2B", "GSTR-3B", "DRC-01C")),
    "C3_MISSING_IN_2B": ExplanationSpec("cgst_section_16", ("furnished by the supplier",)),
    "C4_CREDIT_NOTE_NOT_IN_BOOKS": ExplanationSpec("cgst_rule_88d", ("GSTR-2B", "GSTR-3B", "DRC-01C")),
    "C5_FIX_GSTR1_BEFORE_3B": ExplanationSpec("gstn_advisory_3b_hard_lock", ("GSTR-1A",)),
    "C6_FILING_STATUS": ExplanationSpec("cgst_section_47", ("late fee",)),
    "C6_TIME_BAR": ExplanationSpec("gstn_advisory_time_bar", ("three years",)),
}


@dataclass
class Explanation:
    status: str
    text: str
    citations: List[Citation]
    source: str  # template | llm | ask_ca

    def to_dict(self) -> Dict[str, Any]:
        return {"status": self.status, "text": self.text, "citations": [c.to_dict() for c in self.citations],
                "source": self.source}


class Rewriter:
    """Optional LLM rewording. Receives only the finding sentence, the template explanation and the quote."""

    def rewrite(self, finding_sentence: str, explanation: str, quote: str, locale: str) -> Optional[str]:  # pragma: no cover
        raise NotImplementedError


_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def _numbers(text: str) -> set:
    return {n.replace(",", "") for n in _NUMBER.findall(text)}


def safe_rewrite(rewriter: Optional[Rewriter], finding_sentence: str, explanation: str, quote: str, locale: str) -> Optional[str]:
    """LLM output, or None if there is no rewriter, it fails, or it adds any number not in the inputs."""
    if rewriter is None:
        return None
    try:
        out = rewriter.rewrite(finding_sentence, explanation, quote, locale)
    except Exception:
        return None
    if not out or len(out) > 700 or "http" in out.lower():
        return None
    if not _numbers(out) <= _numbers(finding_sentence + " " + explanation + " " + quote):
        return None
    return out.strip()


def explain(finding: Mapping[str, Any], corpus: Corpus, rewriter: Optional[Rewriter] = None, locale: str = "en") -> Optional[Explanation]:
    """Explanation for a red or yellow finding; None for green ones."""
    if finding["light"] == "green":
        return None
    spec = SPECS.get(finding["code"])
    citation = corpus.find(spec.doc_id, spec.keywords) if spec else None
    if citation is None:
        return Explanation(INSUFFICIENT, t("explain.ask_ca", locale), [], "ask_ca")
    if _REPEAL.search(citation.quote):
        return Explanation(CONTRADICTED, t("explain.ask_ca", locale), [citation], "ask_ca")
    key = f"explain.{finding['code']}"
    if finding["code"] == "C6_FILING_STATUS":
        key += f".{finding['facts']['state']}"
    text = t(key, locale)
    reworded = safe_rewrite(rewriter, sentence(finding, locale), text, citation.quote, locale)
    return Explanation(SUPPORTED, reworded or text, [citation], "llm" if reworded else "template")


def explain_report(report: Mapping[str, Any], corpus: Corpus, rewriter: Optional[Rewriter] = None,
                   locale: str = "en") -> List[Optional[Dict[str, Any]]]:
    """One entry per finding, in the report's order."""
    out = []
    for f in report["findings"]:
        e = explain(f, corpus, rewriter, locale)
        out.append(e.to_dict() if e else None)
    return out
