"""Interface translations.

The source strings in the code are English and double as lookup keys. Every other
language is a JSON catalog in locales/<code>.json mapping English text to its
translation; a missing entry falls back to English.
"""
from __future__ import annotations

import json
from pathlib import Path

DEFAULT = "en-US"
LANGUAGES = {"en-US": "English", "pt-BR": "Português (Brasil)"}

_DIR = Path(__file__).resolve().parent / "locales"
_catalogs: dict[str, dict[str, str]] = {
    code: json.loads((_DIR / f"{code}.json").read_text(encoding="utf-8"))
    for code in LANGUAGES if code != DEFAULT}
_current = DEFAULT


def set_language(code: str | None) -> str:
    """Select the interface language; unknown codes fall back to English."""
    global _current
    _current = code if code in LANGUAGES else DEFAULT
    return _current


def get_language() -> str:
    return _current


def t(text: str, **values: object) -> str:
    """Translate `text`, filling its {placeholders} from `values`."""
    text = _catalogs.get(_current, {}).get(text, text)
    return text.format(**values) if values else text
