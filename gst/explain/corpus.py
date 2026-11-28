"""Rules corpus loading and character-exact citation search.

CLI: python -m gst.explain.corpus   (shows which documents are present and which explanations resolve)
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence

import yaml

from gst.settings import GST_DIR

DEFAULT_CORPUS_DIR = GST_DIR.parent / "rules_corpus"
MAX_SPAN_CHARS = 1200  # a cited passage longer than this is not specific enough to quote


@dataclass(frozen=True)
class CorpusDoc:
    id: str
    title: str
    source_url: Optional[str]
    retrieved_on: Optional[str]
    text: Optional[str]  # None when the file hasn't been added yet

    @property
    def present(self) -> bool:
        return bool(self.text and self.text.strip())


@dataclass(frozen=True)
class Citation:
    doc_id: str
    title: str
    source_url: Optional[str]
    start: int
    end: int
    quote: str

    def to_dict(self) -> Dict:
        return {"doc_id": self.doc_id, "title": self.title, "source_url": self.source_url,
                "start": self.start, "end": self.end, "quote": self.quote}


class Corpus:
    def __init__(self, docs: Dict[str, CorpusDoc]):
        self.docs = docs

    @classmethod
    def load(cls, directory: Path = DEFAULT_CORPUS_DIR) -> "Corpus":
        manifest = yaml.safe_load((directory / "manifest.yaml").read_text(encoding="utf-8"))
        docs = {}
        for d in manifest.get("documents", []):
            path = directory / d["file"]
            text = path.read_text(encoding="utf-8") if path.exists() else None
            docs[d["id"]] = CorpusDoc(d["id"], d["title"], d.get("source_url"),
                                      str(d["retrieved_on"]) if d.get("retrieved_on") else None, text)
        return cls(docs)

    def find(self, doc_id: str, keywords: Sequence[str]) -> Optional[Citation]:
        """Shortest sentence or paragraph containing every keyword (case- and whitespace-insensitive).
        The quote is an exact substring of the stored text, with its character offsets."""
        doc = self.docs.get(doc_id)
        if doc is None or not doc.present:
            return None
        text = doc.text
        best = None
        for start, end in _spans(text):
            chunk = _norm(text[start:end])
            if all(_norm(k) in chunk for k in keywords) and (end - start) <= MAX_SPAN_CHARS:
                if best is None or (end - start) < (best[1] - best[0]):
                    best = (start, end)
        if best is None:
            return None
        start, end = best
        quote = text[start:end]
        assert text[start:end] == quote  # character-exact by construction
        return Citation(doc.id, doc.title, doc.source_url, start, end, quote)

    def verify(self, citation: Citation) -> bool:
        doc = self.docs.get(citation.doc_id)
        return bool(doc and doc.present and doc.text[citation.start:citation.end] == citation.quote)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def _spans(text: str) -> List[tuple]:
    """Candidate spans: sentences, then paragraphs (blank-line separated), trimmed of surrounding whitespace."""
    spans = []
    for m in re.finditer(r"[^\n](?:.|\n(?!\s*\n))*", text):  # paragraphs
        spans.append(_trim(text, m.start(), m.end()))
        for s in re.finditer(r"[^.;:]+[.;:]?", text[m.start():m.end()]):  # sentences / clauses
            spans.append(_trim(text, m.start() + s.start(), m.start() + s.end()))
    return [s for s in spans if s[1] > s[0]]


def _trim(text: str, start: int, end: int) -> tuple:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return (start, end)


def _main() -> int:
    from gst.explain.explainer import SPECS

    corpus = Corpus.load()
    print("Rules corpus:", DEFAULT_CORPUS_DIR)
    for d in corpus.docs.values():
        print(f"  [{'x' if d.present else ' '}] {d.id:30} {'source ok' if d.source_url else 'source_url missing'}")
    print("Explanations:")
    for code, spec in SPECS.items():
        found = corpus.find(spec.doc_id, spec.keywords)
        print(f"  {'SUPPORTED   ' if found else 'ASK YOUR CA '} {code:30} <- {spec.doc_id} {list(spec.keywords)}")
    return 0


if __name__ == "__main__":
    sys.exit(_main())
