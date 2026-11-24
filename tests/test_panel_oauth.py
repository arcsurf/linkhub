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
    c.post("/login", data={"password": "admin-pass", "csrf_token": _csrf(r.text)})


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
