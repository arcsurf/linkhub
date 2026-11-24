"""Flujo OAuth completo por el panel web (login → conectar → callback), con LinkedIn simulado."""

import re
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient

from app.hub import Hub
from app.main import create_app
from app.store import Store

from .conftest import FakeApis


def _csrf(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def test_panel_oauth_callback_connects_linkedin(settings):
    fake = FakeApis()
    hub = Hub(settings, Store(settings.db_path, settings.secret_key),
              http=httpx.AsyncClient(transport=httpx.MockTransport(fake)))
    app = create_app(settings, hub)
    with TestClient(app, base_url="https://linkhub.test") as c:
        r = c.get("/login")
        c.post("/login", data={"password": "admin-pass", "csrf_token": _csrf(r.text)})
        page = c.get("/integrations/linkedin")
        c.post("/integrations/linkedin/app", data={"client_id": "cid", "client_secret": "sec", "csrf_token": _csrf(page.text)})
        go = c.get("/connect/linkedin", follow_redirects=False)
        assert go.status_code == 303, go.text
        state = parse_qs(urlparse(go.headers["location"]).query)["state"][0]
        back = c.get(f"/oauth/callback/linkedin?code=good-code&state={state}")
        assert "Conectado: Ariel Couso" in back.text, back.text[:2000]
    assert hub.connection_state(hub._integration("linkedin"))["can_execute"] is True
