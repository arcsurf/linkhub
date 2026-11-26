"""Flujo OAuth completo por el panel web (login → + → login del proveedor → callback), con LinkedIn simulado."""

import re
from dataclasses import replace
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient

from app.core.hub import build_hub
from app.main import create_app

from .conftest import FakeApis


def _csrf(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def _app(settings):
    settings = replace(settings, provider_apps={"linkedin": ("cid", "sec")})
    hub = build_hub(settings, http=httpx.AsyncClient(transport=httpx.MockTransport(FakeApis())))
    return hub, create_app(settings, hub)


def _login(c: TestClient) -> None:
    r = c.get("/login")
    c.post("/login", data={"username": "admin", "password": "admin-pass", "csrf_token": _csrf(r.text)})


def test_panel_oauth_callback_connects_linkedin(settings):
    hub, app = _app(settings)
    with TestClient(app, base_url="https://linkhub.test") as c:
        _login(c)
        go = c.get("/connect/linkedin?next=/", follow_redirects=False)
        assert go.status_code == 303, go.text
        assert go.headers["location"].startswith("https://www.linkedin.com/oauth/v2/authorization?")
        state = parse_qs(urlparse(go.headers["location"]).query)["state"][0]
        back = c.get(f"/oauth/callback/linkedin?code=good-code&state={state}")
        assert "Conectado: Ariel Couso" in back.text, back.text[:2000]
        assert back.url.path == "/"  # vuelve a donde se tocó "+"
        page = c.get("/integrations/linkedin").text
        assert "Último intento de conexión" in page and "connected" in page and "días" in page
    assert hub.connection_state(hub._integration("linkedin"))["can_execute"] is True


def test_provider_error_and_missing_session_are_recorded(settings):
    hub, app = _app(settings)
    with TestClient(app, base_url="https://linkhub.test") as c:
        _login(c)
        go = c.get("/connect/linkedin", follow_redirects=False)
        state = parse_qs(urlparse(go.headers["location"]).query)["state"][0]
        back = c.get(f"/oauth/callback/linkedin?error=invalid_scope_error&error_description=nope&state={state}")
        assert "w_member_social" in back.text  # pista de qué scopes faltan
        ev = hub.connection_state(hub._integration("linkedin"))["last_oauth_event"]
        assert ev["kind"] == "provider_error" and "invalid_scope_error" in ev["message"]

        c.cookies.clear()  # vuelve del proveedor sin la cookie de sesión
        r = c.get("/oauth/callback/linkedin?code=x&state=y", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/login"
    assert hub.connection_state(hub._integration("linkedin"))["last_oauth_event"]["kind"] == "callback_without_session"


def test_provider_test_buttons_from_panel(settings):
    hub, app = _app(settings)
    with TestClient(app, base_url="https://linkhub.test") as c:
        _login(c)
        page = c.get("/settings/providers/linkedin")
        assert "Probar credenciales" in page.text and "Probar con inicio de sesión" in page.text
        go = c.post("/settings/providers/linkedin/test-login", data={"csrf_token": _csrf(page.text)},
                    follow_redirects=False)
        assert go.headers["location"].startswith("https://www.linkedin.com/oauth/v2/authorization?")
        q = parse_qs(urlparse(go.headers["location"]).query)
        assert q["scope"] == ["openid profile"]
        back = c.get(f"/oauth/callback/linkedin?code=good-code&state={q['state'][0]}")
        assert back.url.path == "/settings/providers/linkedin" and "El token se descartó" in back.text
        assert "Última prueba (con inicio de sesión)" in back.text
        assert hub.repo.list_connections("default") == []
        # el usuario cancela en LinkedIn durante la prueba
        go = c.post("/settings/providers/linkedin/test-login", data={"csrf_token": _csrf(back.text)},
                    follow_redirects=False)
        st = parse_qs(urlparse(go.headers["location"]).query)["state"][0]
        cancel = c.get(f"/oauth/callback/linkedin?error=user_cancelled_login&state={st}")
        assert cancel.url.path == "/settings/providers/linkedin" and "falló" in cancel.text
        assert hub.oauth.last_test("linkedin")["status"] == "fail"


def test_panel_app_key_and_trello_fragment(settings):
    hub, app = _app(settings)
    with TestClient(app, base_url="https://linkhub.test") as c:
        _login(c)
        # Telegram: "+" lleva a configurar el token del bot; al guardar vuelve a la app, lista para usar
        page = c.get("/connect/telegram")
        assert page.url.path == "/settings/providers/telegram"
        assert 'name="f_bot_token"' in page.text and 'name="client_id"' not in page.text
        assert "Probar con inicio de sesión" not in page.text
        saved = c.post("/settings/providers/telegram", data={"f_bot_token": "1:SECRET", "csrf_token": _csrf(page.text)})
        assert saved.url.path == "/integrations/telegram" and "Lista para usar" in saved.text
        assert "1:SECRET" not in c.get("/settings/providers/telegram").text
        # Trello: API key sin secret; el callback sin código muestra la página que lee el fragmento
        tp = c.get("/settings/providers/trello")
        assert "API key" in tp.text and 'name="client_secret"' not in tp.text
        c.post("/settings/providers/trello", data={"client_id": "TKEY", "csrf_token": _csrf(tp.text)})
        go = c.get("/connect/trello", follow_redirects=False)
        ret = parse_qs(urlparse(go.headers["location"]).query)["return_url"][0]
        state = parse_qs(urlparse(ret).query)["state"][0]
        frag = c.get(f"/oauth/callback/trello?state={state}")
        assert 'action="/oauth/fragment/trello"' in frag.text and "/static/fragment.js" in frag.text
        # sin CSRF no se acepta el token
        c.post("/oauth/fragment/trello", data={"state": state, "token": "T"})
        assert hub.repo.list_connections("default", "trello") == []
        # el usuario cancela en Trello: no hay token
        back = c.post("/oauth/fragment/trello", data={"state": state, "token": "", "error": "denied",
                                                      "csrf_token": _csrf(frag.text)})
        assert "no devolvió un token" in back.text
