"""Centralized multilingual (EN/HI/GU) translation loader with explicit fallback handling."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from flask import current_app, g, session

I18N_DIR = Path(__file__).resolve().parent


@lru_cache(maxsize=8)
def load_locale(lang: str) -> dict[str, Any]:
    """Load and cache JSON translation catalog for a language code."""
    path = I18N_DIR / f"{lang}.json"
    if not path.exists():
        path = I18N_DIR / "en.json"
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _lookup_dotted(catalog: dict[str, Any], key: str) -> str | None:
    node: Any = catalog
    for part in key.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return None
    return str(node) if isinstance(node, (str, int, float)) else None


def get_current_language() -> str:
    """Resolve active UI language from authenticated user, session, or default."""
    supported = current_app.config.get("SUPPORTED_LANGUAGES", ("en", "hi", "gu"))
    user = getattr(g, "current_user", None)
    if user and user.preferred_language in supported:
        return user.preferred_language
    sess_lang = session.get("lang")
    if sess_lang in supported:
        return sess_lang
    return current_app.config.get("DEFAULT_LANGUAGE", "en")


def translate(key: str, lang: str | None = None, **kwargs: Any) -> str:
    """Translate a key in active language, falling back to English with explicit marker if missing."""
    active_lang = lang or get_current_language()
    catalog = load_locale(active_lang)
    value = _lookup_dotted(catalog, key)

    if value is None and active_lang != "en":
        fallback = _lookup_dotted(load_locale("en"), key)
        if fallback is not None:
            formatted = fallback.format(**kwargs) if kwargs else fallback
            return f"{formatted} [EN]"

    if value is None:
        return key

    return value.format(**kwargs) if kwargs else value


def localized_field(obj: Any, base_field: str, lang: str | None = None) -> tuple[str, bool]:
    """Return (text, is_fallback) from DB model having _en/_hi/_gu localized columns."""
    active_lang = lang or get_current_language()
    val = getattr(obj, f"{base_field}_{active_lang}", None)
    if val:
        return val, False
    en_val = getattr(obj, f"{base_field}_en", None) or ""
    return en_val, active_lang != "en" and bool(en_val)

