import json
import os
import time

import httpx
import pytest
from cryptography.fernet import Fernet

from app.core.config import Settings
from app.core.hub import build_hub


class FakeApis:
    """Simula las APIs de LinkedIn, Instagram y GitHub y registra cada pedido."""

    def __init__(self):
        self.calls: list[httpx.Request] = []
        self.ig_status = "FINISHED"

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        u = req.url
        host, path = u.host, u.path
        # --- LinkedIn
        if host == "www.linkedin.com" and path == "/oauth/v2/accessToken":
            form = dict(x.split("=", 1) for x in req.content.decode().split("&"))
            assert form["code"] == "good-code"
            return httpx.Response(200, json={"access_token": "li-token", "expires_in": 5184000, "scope": "w_member_social"})
        if host == "api.linkedin.com" and path == "/v2/userinfo":
            if req.headers["authorization"] != "Bearer li-token":
                return httpx.Response(401, json={"message": "Invalid access token"})
            return httpx.Response(200, json={"sub": "PfE1xxn0Ez", "name": "Ariel Couso", "email": "a@example.com"})
        if host == "api.linkedin.com" and path == "/rest/posts" and req.method == "POST":
            body = json.loads(req.content)
            assert req.headers["linkedin-version"]
            return httpx.Response(201, headers={"x-restli-id": "urn:li:share:123"}, json={})
        if host == "api.linkedin.com" and path.startswith("/rest/posts/") and req.method == "DELETE":
            return httpx.Response(204)
        if host == "api.linkedin.com" and path == "/rest/images":
            return httpx.Response(200, json={"value": {"uploadUrl": "https://upload.linkedin.test/up", "image": "urn:li:image:9"}})
        if host == "upload.linkedin.test":
            return httpx.Response(201)
        if host == "news.example.com":
            return httpx.Response(200, text=(
                '<html><head><title>Fallback</title>'
                '<meta property="og:title" content="Radware: API expuesta &amp; claves filtradas">'
                "<meta name='twitter:description' content='Resumen de la nota'>"
                '<meta property="og:image" content="https://img.example.com/og.jpg"></head></html>'))
        if host == "img.example.com":
            return httpx.Response(200, content=b"\xff\xd8\xff\xe0fakejpeg", headers={"content-type": "image/jpeg"})
        # --- Instagram
        if host == "api.instagram.com" and path == "/oauth/access_token":
            return httpx.Response(200, json={"access_token": "ig-short", "user_id": 1789, "permissions": "instagram_business_basic"})
        if host == "graph.instagram.com" and path == "/access_token":
            assert u.params["grant_type"] == "ig_exchange_token"
            return httpx.Response(200, json={"access_token": "ig-long", "expires_in": 5183944})
        if host == "graph.instagram.com" and path == "/refresh_access_token":
            return httpx.Response(200, json={"access_token": "ig-refreshed", "expires_in": 5183944})
        if host == "graph.instagram.com" and path.endswith("/me"):
            return httpx.Response(200, json={"user_id": "1789", "username": "arisurfing", "account_type": "MEDIA_CREATOR"})
        if host == "graph.instagram.com" and path.endswith("/1789/media"):
            return httpx.Response(200, json={"id": "container-1"})
        if host == "graph.instagram.com" and path.endswith("/container-1"):
            return httpx.Response(200, json={"status_code": self.ig_status})
        if host == "graph.instagram.com" and path.endswith("/1789/media_publish"):
            return httpx.Response(200, json={"id": "media-77"})
        if host == "graph.instagram.com" and path.endswith("/media-77"):
            return httpx.Response(200, json={"permalink": "https://www.instagram.com/p/abc/"})
        # --- GitHub
        if host == "api.github.com" and path == "/user":
            if req.headers["authorization"] != "Bearer ghp_good":
                return httpx.Response(401, json={"message": "Bad credentials"})
            return httpx.Response(200, json={"login": "arcsurf", "name": "Ariel", "id": 1, "html_url": "https://github.com/arcsurf"})
        if host == "api.github.com" and path == "/repos/arcsurf/x/issues" and req.method == "POST":
            return httpx.Response(201, json={"number": 7, "html_url": "https://github.com/arcsurf/x/issues/7"})
        return httpx.Response(404, json={"error": f"ruta no simulada {req.method} {u}"})


def fresh_db_url() -> str:
    """Con LINKHUB_TEST_DATABASE_URL (Postgres) cada test arranca con el esquema vacío; si no, SQLite en tmp."""
    url = os.environ.get("LINKHUB_TEST_DATABASE_URL", "")
    if url:
        from sqlalchemy import create_engine, text
        eng = create_engine(url)
        with eng.begin() as c:
            c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        eng.dispose()
    return url


@pytest.fixture
def settings(tmp_path):
    return Settings(
        data_dir=tmp_path,
        database_url=fresh_db_url(),
        secret_keys=(Fernet.generate_key().decode(),),
        api_key="test-api-key",
        admin_password="admin-pass",
        base_url="https://linkhub.test",
    )


@pytest.fixture
def fake():
    return FakeApis()


@pytest.fixture
def hub(settings, fake):
    return build_hub(settings, http=httpx.AsyncClient(transport=httpx.MockTransport(fake)))


@pytest.fixture(autouse=True)
def _media_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("LINKHUB_DATA_DIR", str(tmp_path))
    (tmp_path / "media").mkdir(exist_ok=True)


def now():
    return time.time()
