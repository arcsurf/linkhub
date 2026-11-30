"""Panel translations.

English is the source language: every translatable string is written in English in the templates (``_("…")``)
and in Python (``N_("…")``), and that English text is the key in ``locales/<lang>.json``. A missing key falls
back to English, so an untranslated string never breaks a page.

Language: ``linkhub_lang`` cookie (selector in the sidebar and on the login screen) → ``LINKHUB_LANGUAGE``
→ English.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from markupsafe import Markup

DEFAULT_LANGUAGE = "en"
# Native names: the selector shows each language in its own language.
LANGUAGES: dict[str, str] = {
    "en": "English",
    "es": "Español",
    "de": "Deutsch",
    "fr": "Français",
    "sv": "Svenska",
    "zh": "中文",
    "ja": "日本語",
}
COOKIE = "linkhub_lang"
LOCALES_DIR = Path(__file__).parent / "locales"


def N_(msg: str) -> str:
    """Marks a Python string as translatable (it is translated when shown, not here)."""
    return msg


@lru_cache(maxsize=None)
def catalog(lang: str) -> dict[str, str]:
    if lang == DEFAULT_LANGUAGE or lang not in LANGUAGES:
        return {}
    return json.loads((LOCALES_DIR / f"{lang}.json").read_text(encoding="utf-8"))


def normalize(lang: str | None) -> str | None:
    lang = (lang or "").strip().lower().replace("_", "-").split("-")[0]
    return lang if lang in LANGUAGES else None


def translate(lang: str, msg: str, **params: Any) -> str:
    """Translates ``msg`` and fills ``{params}``. Returns plain text (Jinja escapes it)."""
    text = catalog(lang).get(msg) or msg
    return text.format(**params) if params else text


def translate_html(lang: str, msg: str, **params: Any) -> Markup:
    """For template strings that contain markup (``_h("…<code>x</code>…")``): the catalog text is trusted,
    the parameters are escaped."""
    text = catalog(lang).get(msg) or msg
    return Markup(text).format(**params) if params else Markup(text)


def request_language(request: Any, default: str = DEFAULT_LANGUAGE) -> str:
    return normalize(request.cookies.get(COOKIE)) or normalize(default) or DEFAULT_LANGUAGE
