"""
Locale detection and translation loading.

Language is auto-detected from the OS locale (and, for the web UI, from the
browser's Accept-Language header) -- no hardcoded language. Supported
languages: zh (Simplified Chinese), en (English, default fallback).
"""
from __future__ import annotations

import json
import locale
import os
from functools import lru_cache
from pathlib import Path

LOCALES_DIR = Path(__file__).parent / "locales"
SUPPORTED = ("zh", "en")
DEFAULT = "en"


def detect_os_language() -> str:
    """Detect the host OS's language, independent of any HTTP request.

    Used for CLI output and for generated files (e.g. the xlsx report)
    when no explicit language was requested by the client.
    """
    env_override = os.environ.get("PHYX_SHIELD_LANG")
    if env_override:
        return normalize(env_override)
    try:
        lang, _ = locale.getlocale()
    except Exception:
        lang = None
    if not lang:
        try:
            lang = locale.getdefaultlocale()[0]
        except Exception:
            lang = None
    return normalize(lang or "")


def normalize(tag: str) -> str:
    tag = (tag or "").lower().replace("_", "-")
    if tag.startswith("zh"):
        return "zh"
    return DEFAULT


def pick_language(accept_language_header: str | None, fallback: str | None = None) -> str:
    """Pick a language from an HTTP Accept-Language header, falling back to
    the OS language and finally to the default (English)."""
    if accept_language_header:
        for part in accept_language_header.split(","):
            tag = part.split(";")[0].strip()
            lang = normalize(tag)
            if lang in SUPPORTED:
                return lang
    if fallback:
        lang = normalize(fallback)
        if lang in SUPPORTED:
            return lang
    return detect_os_language()


@lru_cache(maxsize=None)
def _load(lang: str) -> dict:
    path = LOCALES_DIR / f"{lang}.json"
    if not path.exists():
        path = LOCALES_DIR / f"{DEFAULT}.json"
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def translations(lang: str | None = None) -> dict:
    lang = normalize(lang) if lang else detect_os_language()
    if lang not in SUPPORTED:
        lang = DEFAULT
    return _load(lang)


def t(key: str, lang: str | None = None, **kwargs) -> str:
    d = translations(lang)
    s = d.get(key, key)
    if kwargs:
        try:
            return s.format(**kwargs)
        except Exception:
            return s
    return s
