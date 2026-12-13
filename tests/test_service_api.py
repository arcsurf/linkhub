"""API de servicio: tenants, links de conexión sin sesión del panel, conexiones y ejecución."""

from dataclasses import replace
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.hub import build_hub
from app.main import create_app

from .conftest import FakeApis

KEY = "svc-key-123"
APP = "https://app.abc.test"


@pytest.fixture
def client(settings):
    settings = replace(settings, provider_apps={"linkedin": ("cid", "sec")}, service_key=KEY,
                       service_return_origins=(APP,))
    hub = build_hub(settings, http=httpx.AsyncClient(transport=httpx.MockTransport(FakeApis())))
    with TestClient(create_app(settings, hub), base_url="https://linkhub.test") as c:
        c.hub = hub
        yield c


def _auth(tenant: str | None = None) -> dict[str, str]:
    h = {"Authorization": f"Bearer {KEY}"}
    if tenant:
        h["X-LinkHub-Tenant"] = tenant
    return h


def _tenant(c) -> str:
    r = c.post("/api/service/v1/tenants", json={"name": "Cliente 1"}, headers=_auth())
    assert r.status_code == 201, r.text
    return r.json()["tenant_id"]


def _connect(c, tenant: str) -> dict:
    r = c.post("/api/service/v1/connect-links", headers=_auth(tenant),
               json={"integration_id": "linkedin", "return_url": f"{APP}/integrations/callback"})
    assert r.status_code == 200, r.text
    go = c.get(r.json()["url"], follow_redirects=False)
    assert go.status_code == 303 and go.headers["location"].startswith("https://www.linkedin.com/oauth/v2/")
    state = parse_qs(urlparse(go.headers["location"]).query)["state"][0]
    back = c.get(f"/oauth/callback/linkedin?code=good-code&state={state}", follow_redirects=False)
    assert back.status_code == 303
    return {k: v[0] for k, v in parse_qs(urlparse(back.headers["location"]).query).items()} | {
        "_location": back.headers["location"]}


def test_requires_service_key(client):
    assert client.post("/api/service/v1/tenants", json={"name": "x"}).status_code == 401
    r = client.post("/api/service/v1/tenants", json={"name": "x"}, headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"
    assert client.get("/api/service/v1/connections", headers=_auth()).json()["error"]["code"] == "missing_tenant"
    assert client.get("/api/service/v1/connections", headers=_auth("t_nope")).status_code == 404


def test_disabled_without_key(settings):
    hub = build_hub(settings, http=httpx.AsyncClient(transport=httpx.MockTransport(FakeApis())))
    with TestClient(create_app(settings, hub), base_url="https://linkhub.test") as c:
        r = c.post("/api/service/v1/tenants", json={"name": "x"}, headers=_auth())
        assert r.status_code == 404 and r.json()["error"]["code"] == "service_api_disabled"


def test_connect_without_panel_session_and_execute(client):
    tenant = _tenant(client)
    back = _connect(client, tenant)
    assert back["_location"].startswith(f"{APP}/integrations/callback?")
    assert back["status"] == "connected" and back["integration_id"] == "linkedin"
    assert back["account_label"].startswith("Ariel Couso")

    conns = client.get("/api/service/v1/connections", headers=_auth(tenant)).json()
    assert conns["total"] == 1 and conns["items"][0]["id"] == int(back["connection_id"])
    assert "credentials" not in conns["items"][0]

    integ = client.get("/api/service/v1/integrations?category=social", headers=_auth(tenant)).json()
    li = next(i for i in integ["items"] if i["integration_id"] == "linkedin")
    assert li["connected"] is True and all(i["category"] == "social" for i in integ["items"])

    me = client.post("/api/service/v1/execute", headers=_auth(tenant),
                     json={"integration_id": "linkedin", "action_id": "get_my_info"}).json()
    author = me["output"]["author_urn"]
    post = client.post("/api/service/v1/execute", headers=_auth(tenant), json={
        "integration_id": "linkedin", "action_id": "create_linked_in_post", "idempotency_key": "post-1",
        "input": {"author": author, "commentary": "Hola #marketing"}})
    assert post.status_code == 200, post.text
    assert post.json()["output"]["x_restli_id"] == "urn:li:share:123"

    # el default tenant (panel) no ve la conexión del tenant de servicio
    assert client.hub.repo.list_connections("default") == []


def test_tenants_are_isolated(client):
    a, b = _tenant(client), _tenant(client)
    _connect(client, a)
    assert client.get("/api/service/v1/connections", headers=_auth(b)).json()["total"] == 0
    r = client.post("/api/service/v1/execute", headers=_auth(b),
                    json={"integration_id": "linkedin", "action_id": "get_my_info"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "not_connected"
    cid = client.get("/api/service/v1/connections", headers=_auth(a)).json()["items"][0]["id"]
    assert client.delete(f"/api/service/v1/connections/{cid}", headers=_auth(b)).status_code == 404
    assert client.delete(f"/api/service/v1/connections/{cid}", headers=_auth(a)).json()["deleted"] is True


def test_return_url_must_be_allowed(client):
    tenant = _tenant(client)
    r = client.post("/api/service/v1/connect-links", headers=_auth(tenant),
                    json={"integration_id": "linkedin", "return_url": "https://evil.test/cb"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "return_url_not_allowed"


def test_tampered_link_and_provider_error(client):
    tenant = _tenant(client)
    assert client.get("/service/connect/garbage", follow_redirects=False).status_code == 400
    r = client.post("/api/service/v1/connect-links", headers=_auth(tenant),
                    json={"integration_id": "linkedin", "return_url": f"{APP}/cb"})
    go = client.get(r.json()["url"], follow_redirects=False)
    state = parse_qs(urlparse(go.headers["location"]).query)["state"][0]
    back = client.get(f"/oauth/callback/linkedin?error=access_denied&state={state}", follow_redirects=False)
    q = parse_qs(urlparse(back.headers["location"]).query)
    assert back.headers["location"].startswith(f"{APP}/cb?")
    assert q["status"] == ["error"] and q["code"] == ["access_denied"]


def test_unconfigured_provider_returns_to_app(client):
    tenant = _tenant(client)
    r = client.post("/api/service/v1/connect-links", headers=_auth(tenant),
                    json={"integration_id": "x", "return_url": f"{APP}/cb"})
    go = client.get(r.json()["url"], follow_redirects=False)
    q = parse_qs(urlparse(go.headers["location"]).query)
    assert go.headers["location"].startswith(f"{APP}/cb?")
    assert q["code"] == ["needs_app_credentials"]
