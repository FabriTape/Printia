"""Ligero sistema de internacionalización (i18n) para Printia.

Zero dependencias externas, carga perezosa de ``locales/<lang>.json`` y
respaldo automático al idioma base (``es``) o al texto original si una clave
aún no fue traducida.
"""

from __future__ import annotations

import json
import locale
import os
from pathlib import Path
from typing import Any

_LOCALES_DIR = Path(__file__).resolve().parent.parent / "locales"
_CURRENT_LANG = "es"
_STRINGS: dict[str, str] = {}
_FALLBACK_STRINGS: dict[str, str] = {}


def detect_system_language() -> str:
    """Detecta el idioma preferido del sistema (``es`` o ``en``)."""
    env_lang = os.environ.get("PRINTIA_LANG", "").strip().lower()
    if env_lang:
        return env_lang.split("_")[0].split("-")[0]
    try:
        loc, _ = locale.getlocale()
        if loc:
            return loc.split("_")[0].split("-")[0].lower()
    except Exception:
        pass
    return "es"


def available_languages() -> list[str]:
    """Lista los códigos de idioma disponibles en ``locales/``."""
    if not _LOCALES_DIR.is_dir():
        return ["es"]
    langs = sorted(
        p.stem for p in _LOCALES_DIR.glob("*.json") if not p.stem.endswith(".cache")
    )
    return langs or ["es"]


def load_language(lang: str | None = None) -> str:
    """Carga el archivo ``locales/<lang>.json`` y el respaldo ``es.json``."""
    global _CURRENT_LANG, _STRINGS, _FALLBACK_STRINGS

    target = (lang or detect_system_language() or "es").lower()
    es_path = _LOCALES_DIR / "es.json"
    if es_path.is_file():
        try:
            _FALLBACK_STRINGS = json.loads(es_path.read_text(encoding="utf-8"))
        except Exception:
            _FALLBACK_STRINGS = {}

    target_path = _LOCALES_DIR / f"{target}.json"
    if target_path.is_file():
        try:
            _STRINGS = json.loads(target_path.read_text(encoding="utf-8"))
            _CURRENT_LANG = target
            return _CURRENT_LANG
        except Exception:
            pass

    _STRINGS = dict(_FALLBACK_STRINGS)
    _CURRENT_LANG = "es"
    return _CURRENT_LANG


def get_language() -> str:
    """Devuelve el código de idioma actualmente cargado."""
    return _CURRENT_LANG


def t(key: str, default: str | None = None, **kwargs: Any) -> str:
    """Traduce ``key`` aplicando interpolación segura si se pasan ``kwargs``."""
    text = _STRINGS.get(key) or _FALLBACK_STRINGS.get(key) or default or key
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text
