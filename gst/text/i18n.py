"""Tiny string lookup over JSON files (en complete; kn/hi fall back to en until translated)."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Dict

STRINGS_DIR = Path(__file__).with_name("strings")
DEFAULT_LOCALE = "en"
SUPPORTED_LOCALES = ("en", "kn", "hi")


@lru_cache(maxsize=None)
def _strings(locale: str) -> Dict[str, str]:
    with open(STRINGS_DIR / f"{locale}.json", encoding="utf-8") as fh:
        return json.load(fh)


def t(key: str, locale: str = DEFAULT_LOCALE, **params: object) -> str:
    """Translated string for `key`, formatted with `params`. Missing keys fall back to English."""
    loc = locale if locale in SUPPORTED_LOCALES else DEFAULT_LOCALE
    template = _strings(loc).get(key) or _strings(DEFAULT_LOCALE)[key]
    return template.format(**params)
