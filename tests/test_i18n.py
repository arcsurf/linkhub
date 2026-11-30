"""Idiomas del panel: catálogos completos, selector, idioma por defecto y escape de parámetros."""

from __future__ import annotations

import importlib.util
import json
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.hub import build_hub
from app.main import create_app
from app.web.i18n import LANGUAGES, LOCALES_DIR, translate, translate_html

from .conftest import FakeApis
from .test_users import BASE, login

ROOT = Path(__file__).resolve().parent.parent


def _keys_module():
    spec = importlib.util.spec_from_file_location("i18n_keys", ROOT / "scripts" / "i18n_keys.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _app(settings, **overrides):
    settings = replace(settings, **overrides)
    hub = build_hub(settings, http=httpx.AsyncClient(transport=httpx.MockTransport(FakeApis())))
    return create_app(settings, hub)


def test_languages_offered():
    assert list(LANGUAGES) == ["en", "es", "de", "fr", "sv", "zh", "ja"]
    assert sorted(p.stem for p in LOCALES_DIR.glob("*.json")) == sorted(set(LANGUAGES) - {"en"})


@pytest.mark.parametrize("lang", [code for code in LANGUAGES if code != "en"])
def test_catalog_is_complete_and_keeps_placeholders(lang):
    mod = _keys_module()
    cat = json.loads((LOCALES_DIR / f"{lang}.json").read_text(encoding="utf-8"))
    keys = mod.keys()
    assert [k for k in keys if k not in cat] == []
    assert [k for k in cat if k not in keys] == []
    assert [(k, p) for k, v in cat.items() for p in mod.shape_problems(k, v)] == []


def test_translate_falls_back_to_english_and_escapes_params():
    assert translate("es", "Connections") == "Conexiones"
    assert translate("es", "not in any catalog") == "not in any catalog"
    assert translate("ja", "{n} days", n=3) == "3 日"
    html = translate_html("en", "Account: <strong>{name}</strong>. Saving it signs out every open session.",
                          name="<script>")
    assert "<strong>&lt;script&gt;</strong>" in str(html)


def test_english_is_the_default(settings):
    with TestClient(_app(settings), base_url=BASE) as c:
        page = c.get("/login").text
        assert '<html lang="en">' in page and "Username or email" in page
        assert 'value="ja" ' in page and "日本語" in page  # el selector ofrece todos los idiomas


def test_language_switch_with_cookie(settings):
    with TestClient(_app(settings), base_url=BASE) as c:
        r = c.get("/lang?code=es&next=/login")
        assert r.url.path == "/login" and '<html lang="es">' in r.text and "Usuario o email" in r.text
        assert "Usuario o contraseña incorrectos" in login(c, "admin", "mala").text  # los avisos también
        ok = login(c, "admin", "admin-pass")
        assert "Conexiones" in ok.text and "Datos públicos" in ok.text
        assert "Idiomas disponibles" in c.get("/account").text
        de = c.get("/lang?code=de&next=/settings")
        assert de.url.path == "/settings" and "Einstellungen" in de.text
        # código desconocido o redirección externa: no cambia nada y no sale del panel
        same = c.get("/lang?code=xx&next=https://evil.example/")
        assert same.url.path == "/" and "Verbindungen" in same.text


def test_default_language_from_settings(settings):
    with TestClient(_app(settings, language="fr"), base_url=BASE) as c:
        assert "Nom d&#39;utilisateur ou e-mail" in c.get("/login").text
        assert "Username or email" in c.get("/lang?code=en&next=/login").text
