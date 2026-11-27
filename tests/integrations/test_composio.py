"""Composio como modo de conexión: link de conexión, callback, ejecución por el proxy y baja."""

import base64
import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from app.core.errors import HubError
from app.core.tenancy import DEFAULT_TENANT as T

from .conftest import Router, connect

pytestmark = pytest.mark.anyio
body = Router.body
API = "https://backend.composio.dev/api/v3.1"


def _setup(ihub, api):
    ihub.apps.save("composio", "", "", {"api_key": "ck_test"})
    ihub.composio.set_mode("google", "composio")
    api.add("GET", f"{API}/auth_configs", {"items": []})
    api.add("POST", f"{API}/auth_configs", {"auth_config": {"id": "ac_gmail"}}, status=201)
    api.add("POST", f"{API}/connected_accounts/link",
            {"redirect_url": "https://connect.composio.dev/link/ln_1", "connected_account_id": "ca_1"}, status=201)


async def test_mode_makes_app_ready_without_own_app(ihub, api):
    gmail = ihub._integration("gmail")
    assert ihub.connection_state(gmail)["state"] == "needs_app_credentials"
    ihub.composio.set_mode("google", "composio")
    assert ihub.connection_state(gmail)["state"] == "needs_app_credentials"  # falta la API key de Composio
    ihub.apps.save("composio", "", "", {"api_key": "ck_test"})
    assert ihub.connection_state(gmail)["state"] == "not_connected"
    # Forms no tiene auth gestionada en Composio: sigue necesitando app propia
    assert ihub.connection_state(ihub._integration("google_forms"))["state"] == "needs_app_credentials"


async def test_connect_flow_and_callback(ihub, api):
    _setup(ihub, api)
    redirect = await ihub.oauth.start_composio(ihub._integration("gmail"))
    assert redirect == "https://connect.composio.dev/link/ln_1"
    created = body(api.last("POST", f"{API}/auth_configs"))
    assert created == {"toolkit": {"slug": "gmail"}, "auth_config": {"type": "use_composio_managed_auth"}}
    link = body(api.last("POST", f"{API}/connected_accounts/link"))
    assert link["auth_config_id"] == "ac_gmail" and link["user_id"] == "linkhub-default"
    state = parse_qs(urlparse(link["callback_url"]).query)["state"][0]
    assert api.last("POST", f"{API}/connected_accounts/link").headers["x-api-key"] == "ck_test"
    # el auth config queda cacheado
    await ihub.oauth.start_composio(ihub._integration("gmail"))
    assert len([c for c in api.calls if c.method == "POST" and c.url.path.endswith("/auth_configs")]) == 1

    api.add("GET", f"{API}/connected_accounts/ca_1", {"id": "ca_1", "status": "ACTIVE", "toolkit": {"slug": "GMAIL"},
                                                      "user_id": "linkhub-default"})
    api.add("POST", f"{API}/tools/execute/proxy",
            {"data": {"email": "yo@gmail.com"}, "status": 200, "headers": {"content-type": "application/json"}})
    res = await ihub.oauth.composio_callback(state, "success", "ca_1")
    assert res["account_label"] == "yo@gmail.com"
    creds = ihub.repo.get_connection(T, "gmail")["credentials"]
    assert creds["via"] == "composio" and creds["connected_account_id"] == "ca_1"
    with pytest.raises(HubError):  # state de un solo uso
        await ihub.oauth.composio_callback(state, "success", "ca_1")


async def test_callback_rejects_foreign_account(ihub, api):
    _setup(ihub, api)
    await ihub.oauth.start_composio(ihub._integration("gmail"))
    state = parse_qs(urlparse(body(api.last("POST", f"{API}/connected_accounts/link"))["callback_url"]).query)["state"][0]
    api.add("GET", f"{API}/connected_accounts/ca_x", {"id": "ca_x", "status": "ACTIVE", "toolkit": {"slug": "gmail"},
                                                      "user_id": "linkhub-otro-tenant"})
    with pytest.raises(HubError) as e:
        await ihub.oauth.composio_callback(state, "success", "ca_x")
    assert e.value.code == "invalid_state"
    assert ihub.repo.list_connections(T, "gmail") == []


async def test_actions_run_through_proxy(ihub, api):
    ihub.apps.save("composio", "", "", {"api_key": "ck_test"})
    connect(ihub, "gmail", {"via": "composio", "connected_account_id": "ca_1", "access_token": "composio"})
    api.add("POST", f"{API}/tools/execute/proxy", {"data": {"id": "m1", "threadId": "t1"}, "status": 200, "headers": {}})
    out = await ihub.execute("gmail", "send_email", {"to": "a@x.com", "subject": "Hola", "body": "B"}, confirm=True)
    assert out["output"]["id"] == "m1"
    req = api.last("POST", f"{API}/tools/execute/proxy")
    sent = body(req)
    assert req.headers["x-api-key"] == "ck_test"
    assert sent["connected_account_id"] == "ca_1" and sent["method"] == "POST"
    assert sent["endpoint"] == "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
    assert "raw" in sent["body"]
    assert not any(p["name"].lower() == "authorization" for p in sent["parameters"])  # el token lo pone Composio
    assert not [c for c in api.calls if c.url.host == "gmail.googleapis.com"]  # nunca se llamó directo


async def test_proxy_query_binary_and_errors(ihub, api):
    ihub.apps.save("composio", "", "", {"api_key": "ck_test"})
    connect(ihub, "dropbox", {"via": "composio", "connected_account_id": "ca_d", "access_token": "composio"})
    api.add("POST", f"{API}/tools/execute/proxy", {"data": {"name": "a.txt", "path_display": "/a.txt"}, "status": 200})
    await ihub.execute("dropbox", "upload_file", {"path": "/a.txt", "content": "hola"}, confirm=True)
    sent = body(api.last("POST", f"{API}/tools/execute/proxy"))
    assert base64.b64decode(sent["binary_body"]["base64"]) == b"hola"
    assert any(p["name"].lower() == "dropbox-api-arg" and p["type"] == "header" for p in sent["parameters"])

    connect(ihub, "google_tasks", {"via": "composio", "connected_account_id": "ca_t", "access_token": "composio"})
    api.add("POST", f"{API}/tools/execute/proxy", {"data": {"items": []}, "status": 200})
    await ihub.execute("google_tasks", "list_tasks", {"show_completed": True})
    params = {p["name"]: p["value"] for p in body(api.last("POST", f"{API}/tools/execute/proxy"))["parameters"]
              if p["type"] == "query"}
    assert params["showCompleted"] == "true"

    api.add("POST", f"{API}/tools/execute/proxy", {"data": {"error": "x"}, "status": 404})
    with pytest.raises(HubError) as e:
        await ihub.execute("google_tasks", "list_tasks", {})
    assert e.value.code == "action_failed" and e.value.details["status"] == 404
    api.add("POST", f"{API}/tools/execute/proxy", {"error": "bad key"}, status=401)
    with pytest.raises(HubError) as e:
        await ihub.execute("google_tasks", "list_tasks", {})
    assert e.value.code == "needs_reauth"


async def test_composio_connection_without_key_fails_cleanly(ihub, api):
    connect(ihub, "gmail", {"via": "composio", "connected_account_id": "ca_1", "access_token": "composio"})
    with pytest.raises(HubError) as e:
        await ihub.execute("gmail", "list_messages", {})
    assert e.value.code == "needs_app_credentials"
    assert ihub.repo.recent_executions(T, 5) == []  # no queda una ejecución colgada


async def test_composio_key_check(ihub, api):
    ihub.apps.save("composio", "", "", {"api_key": "ak_bad"})
    api.add("GET", f"{API}/auth_configs", {"error": "unauthorized"}, status=401)
    assert (await ihub.oauth.run_check("composio"))["status"] == "fail"


async def test_composio_consumer_key_is_explained(ihub, api):
    ihub.apps.save("composio", "", "", {"api_key": "ck_consumer"})
    res = await ihub.oauth.run_check("composio")
    assert res["status"] == "fail"
    assert "ak_" in str(res) and not [c for c in api.calls if c.url.host == "backend.composio.dev"]
