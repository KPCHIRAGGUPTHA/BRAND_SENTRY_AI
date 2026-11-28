"""Optional Gemini rewording of explanations (off unless GST_LLM_API_KEY is set and the business opted in).

Data minimisation: the request contains only the finding sentence (amounts, counts), the template explanation
and the cited rule text. Never names, GSTINs, invoice lists or registers.
"""
from __future__ import annotations

from typing import Optional

from gst.explain.explainer import Rewriter

LANGUAGE = {"en": "simple English", "kn": "simple Kannada", "hi": "simple Hindi"}

PROMPT = """You help a small shop owner in India understand a GST check result.
Rewrite the EXPLANATION in {language}, in at most 3 short sentences a non-accountant understands.
Rules: keep every number exactly as written; add no new numbers, dates, rates or legal claims; no links;
do not give tax advice; end by suggesting they confirm with their CA.

FINDING: {finding}
EXPLANATION: {explanation}
RULE TEXT (for context only): {quote}
"""


class GeminiRewriter(Rewriter):
    def __init__(self, api_key: str, model: str, timeout: float = 8.0, transport=None):
        self.api_key, self.model, self.timeout, self.transport = api_key, model, timeout, transport

    def rewrite(self, finding_sentence: str, explanation: str, quote: str, locale: str) -> Optional[str]:
        import httpx

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        body = {
            "contents": [{"parts": [{"text": PROMPT.format(language=LANGUAGE.get(locale, "simple English"),
                                                        finding=finding_sentence, explanation=explanation,
                                                        quote=quote[:1200])}]}],
            "generationConfig": {"temperature": 0.1, "maxOutputTokens": 300},
        }
        with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
            r = client.post(url, params={"key": self.api_key}, json=body)
            r.raise_for_status()
            data = r.json()
        return data["candidates"][0]["content"]["parts"][0]["text"]


def make_rewriter(provider: str, api_key: str, model: str) -> Optional[Rewriter]:
    if not api_key:
        return None
    if provider == "gemini":
        return GeminiRewriter(api_key, model)
    raise ValueError(f"Unknown LLM provider '{provider}'")
