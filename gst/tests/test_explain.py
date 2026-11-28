"""Cited explanations: exact citations, fail-closed fallbacks, and LLM output validation.
Uses an invented TEST FIXTURE corpus (not law) to exercise the mechanics."""
import json
from pathlib import Path

import httpx
import pytest

from gst.explain.corpus import Corpus
from gst.explain.explainer import CONTRADICTED, INSUFFICIENT, SPECS, SUPPORTED, Rewriter, explain, explain_report
from gst.explain.llm import GeminiRewriter, make_rewriter

FIXTURE = Path(__file__).parent / "fixtures" / "corpus"
GOLDEN = Path(__file__).parent / "golden"
PURCHASES = json.loads((GOLDEN / "2026-10-purchases" / "expected_report.json").read_text(encoding="utf-8"))
SALES = json.loads((GOLDEN / "2026-10-sales" / "expected_report.json").read_text(encoding="utf-8"))
ASK_CA = "We couldn't find the rule text to explain this. Ask your CA about this."


@pytest.fixture
def corpus():
    return Corpus.load(FIXTURE)


def finding(report, code):
    return next(f for f in report["findings"] if f["code"] == code)


def test_supported_explanation_has_character_exact_citation(corpus):
    e = explain(finding(SALES, "C1_OUTWARD_GAP"), corpus)
    assert e.status == SUPPORTED and e.source == "template"
    assert "DRC-01B" in e.text
    c = e.citations[0]
    text = corpus.docs["cgst_rule_88c"].text
    assert text[c.start:c.end] == c.quote
    assert c.quote == "When the amount in FORM GSTR-1 is more than the amount in FORM GSTR-3B, an intimation in FORM GST DRC-01B goes out."
    assert c.source_url == "https://example.invalid/88c" and corpus.verify(c)


def test_missing_document_falls_back_to_ask_ca(corpus):
    e = explain(finding(PURCHASES, "C3_MISSING_IN_2B"), corpus)   # s16 file not present
    assert (e.status, e.text, e.citations, e.source) == (INSUFFICIENT, ASK_CA, [], "ask_ca")


def test_finding_without_a_spec_falls_back(corpus):
    e = explain(finding(PURCHASES, "C7_ITC_HEAD_MISMATCH"), corpus)
    assert e.status == INSUFFICIENT and e.text == ASK_CA


def test_omitted_provision_is_contradicted_not_explained(corpus):
    e = explain(finding(PURCHASES, "C6_FILING_STATUS") | {"light": "yellow"}, corpus)  # s47 fixture says [Omitted]
    assert e.status == CONTRADICTED and e.text == ASK_CA and e.citations


def test_keywords_must_all_be_in_one_passage():
    c = Corpus.load(FIXTURE)
    assert c.find("cgst_rule_88c", ("DRC-01B", "Intro paragraph")) is None
    assert c.find("cgst_rule_88c", ("drc-01b",)) is not None          # case-insensitive
    assert c.find("no_such_doc", ("x",)) is None


def test_green_findings_get_no_explanation(corpus):
    assert explain(finding(PURCHASES, "C6_FILING_STATUS"), corpus) is None  # GSTR-1 filed (green)


def test_real_corpus_without_texts_never_explains():
    """Until official texts are pasted into rules_corpus/texts, every explanation is 'Ask your CA'."""
    real = Corpus.load()
    assert set(SPECS.values()) and all(s.doc_id in real.docs for s in SPECS.values())
    for e in explain_report(PURCHASES, real):
        if e is not None and not any(real.docs[d].present for d in real.docs):
            assert e["status"] == INSUFFICIENT


class FakeRewriter(Rewriter):
    def __init__(self, out=None, error=None):
        self.out, self.error, self.calls = out, error, []

    def rewrite(self, finding_sentence, explanation, quote, locale):
        self.calls.append((finding_sentence, explanation, quote, locale))
        if self.error:
            raise self.error
        return self.out


def test_llm_rewrite_used_when_safe(corpus):
    rw = FakeRewriter("Your 3B shows ₹1,000 less tax than your books. The system may send a DRC-01B notice. Please check with your CA.")
    e = explain(finding(SALES, "C1_OUTWARD_GAP"), corpus, rw)
    assert e.source == "llm" and e.text.startswith("Your 3B shows ₹1,000")
    sent_finding, _, sent_quote, _ = rw.calls[0]
    assert "29" not in sent_finding and "GSTIN" not in sent_finding   # no identifiers sent
    assert sent_quote == e.citations[0].quote


@pytest.mark.parametrize("bad", [
    "Pay ₹5,000 now.",                       # new number
    "Interest is 18% so pay soon.",          # new rate
    "See https://example.com",               # link
    "",                                      # empty
])
def test_llm_rewrite_rejected_if_it_adds_numbers_or_links(corpus, bad):
    e = explain(finding(SALES, "C1_OUTWARD_GAP"), corpus, FakeRewriter(bad))
    assert e.source == "template" and e.status == SUPPORTED


def test_llm_failure_falls_back_to_template(corpus):
    e = explain(finding(SALES, "C1_OUTWARD_GAP"), corpus, FakeRewriter(error=TimeoutError()))
    assert e.source == "template"


def test_gemini_request_shape_and_parsing():
    seen = {}

    def handler(request: httpx.Request):
        seen["url"], seen["body"] = str(request.url), json.loads(request.content)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Simple words."}]}}]})

    rw = GeminiRewriter("k", "gemini-test", transport=httpx.MockTransport(handler))
    assert rw.rewrite("Finding ₹1", "Explanation", "Quote", "kn") == "Simple words."
    assert "models/gemini-test:generateContent" in seen["url"] and "key=k" in seen["url"]
    assert "simple Kannada" in seen["body"]["contents"][0]["parts"][0]["text"]


def test_no_key_means_no_rewriter():
    assert make_rewriter("gemini", "", "m") is None
    with pytest.raises(ValueError):
        make_rewriter("other", "k", "m")
