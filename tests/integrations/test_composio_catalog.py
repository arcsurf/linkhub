"""Catálogo de Composio como integraciones dinámicas cx_<app>."""

from urllib.parse import parse_qs, urlparse

import pytest

from app.core.errors import HubError
from app.core.services.composio_catalog import side_effect_for
from app.core.tenancy import DEFAULT_TENANT as T

from .conftest import Router, connect

pytestmark = pytest.mark.anyio
body = Router.body
API = "https://backend.composio.dev/api/v3.1"

TOOLKITS = {"items": [
    {"slug": "hubspot", "name": "HubSpot", "no_auth": False, "composio_managed_auth_schemes": ["OAUTH2"],
     "deprecated": {"toolkitId": "635cc036"},
     "meta": {"description": "CRM", "categories": [{"name": "CRM"}], "logo": "https://logos.example/hubspot.png"}},
    {"slug": "openweather", "name": "OpenWeather", "no_auth": True, "composio_managed_auth_schemes": [],
     "meta": {"description": "HN"}},
    {"slug": "apikeyonly", "name": "Solo Key", "no_auth": False, "composio_managed_auth_schemes": [],
     "meta": {"description": "x"}},
    {"slug": "gmail", "name": "Gmail", "no_auth": False, "composio_managed_auth_schemes": ["OAUTH2"], "meta": {}},
    {"slug": "twitter", "name": "Twitter", "no_auth": False, "composio_managed_auth_schemes": [], "meta": {}},
    {"slug": "oldapp", "name": "Vieja", "no_auth": True, "deprecated": {"is_deprecated": True}, "meta": {}},
], "next_cursor": None}
TOOLS = {"items": [
    {"slug": "HUBSPOT_LIST_CONTACTS", "description": "Lista contactos",
     "input_parameters": {"type": "object", "properties": {"limit": {"type": "integer"}}, "required": []}},
    {"slug": "HUBSPOT_CREATE_CONTACT", "description": "Crea un contacto", "version": "20261116_01",
     "deprecated": {"is_deprecated": False}, "tags": ["updateHint"],
     "input_parameters": {"type": "object", "properties": {"email": {"type": "string"}}, "required": ["email", "fantasma"]}},
    {"slug": "HUBSPOT_DELETE_CONTACT", "description": "Borra", "input_parameters": None},
    {"slug": "HUBSPOT_FETCH_OWNERS", "description": "Lee", "tags": ["readOnlyHint"], "input_parameters": None},
    {"slug": "HUBSPOT_PURGE", "description": "Borra todo", "tags": ["destructiveHint"], "input_parameters": None},
    {"slug": "HUBSPOT_OLD", "description": "Vieja", "is_deprecated": True, "input_parameters": None},
]}


@pytest.fixture
def cx(ihub, api):
    ihub.apps.save("composio", "", "", {"api_key": "ck_test"})
    api.add("GET", f"{API}/toolkits", TOOLKITS)
    api.add("GET", f"{API}/tools", TOOLS)
    return ihub


def test_side_effect_inference():
    assert side_effect_for("GMAIL_LIST_THREADS") == "read"
    assert side_effect_for("SLACK_SEND_MESSAGE") == "write"
    assert side_effect_for("NOTION_DELETE_BLOCK") == "delete"
    assert side_effect_for("SHEETS_GET_AND_UPDATE_VALUES") == "write"  # ambiguo: se trata como escritura
    assert side_effect_for("SOMETHING_WEIRD") == "write"


async def test_catalog_excludes_natives_and_api_key_apps(cx, api):
    assert await cx.composio_catalog.refresh() == 3
    slugs = {t["slug"] for t in cx.composio_catalog.toolkits()}
    assert slugs == {"hubspot", "openweather", "apikeyonly"}  # gmail, twitter (y hackernews) son nativas
    assert cx.registry.get("cx_hubspot").auth_type == "oauth2"
    assert cx.registry.get("cx_openweather").auth_type == "none"
    assert cx.registry.get("cx_apikeyonly") is None  # requiere API key: no disponible
    found = cx.search("crm")["items"]
    assert found[0]["integration_id"] == "cx_hubspot" and found[0]["via"] == "composio"


async def test_actions_loaded_from_tools(cx, api):
    acts = {a["action_id"]: a for a in (await cx.list_actions_async("cx_hubspot"))["items"]}
    assert set(acts) == {"hubspot_list_contacts", "hubspot_create_contact", "hubspot_delete_contact",
                         "hubspot_fetch_owners", "hubspot_purge"}
    assert acts["hubspot_fetch_owners"]["side_effect_level"] == "read"
    assert acts["hubspot_purge"]["side_effect_level"] == "delete"
    assert acts["hubspot_list_contacts"]["side_effect_level"] == "read"
    assert acts["hubspot_create_contact"]["requires_confirmation"] is True
    assert acts["hubspot_create_contact"]["input_schema"]["required"] == ["email"]  # se limpian requeridos inexistentes
    assert acts["hubspot_delete_contact"]["input_schema"] == {"type": "object", "properties": {}, "required": []}


async def test_execute_connected_tool(cx, api):
    connect(cx, "cx_hubspot", {"via": "composio", "connected_account_id": "ca_h", "access_token": "composio"})
    api.add("POST", f"{API}/tools/execute/HUBSPOT_CREATE_CONTACT",
            {"data": {"id": "c1"}, "successful": True, "error": None})
    with pytest.raises(HubError) as e:
        await cx.execute("cx_hubspot", "hubspot_create_contact", {"email": "a@x.com"})
    assert e.value.code == "confirmation_required"
    out = await cx.execute("cx_hubspot", "hubspot_create_contact", {"email": "a@x.com"}, confirm=True)
    assert out["output"] == {"id": "c1"}
    sent = body(api.last("POST", f"{API}/tools/execute/HUBSPOT_CREATE_CONTACT"))
    assert sent == {"arguments": {"email": "a@x.com"}, "user_id": "linkhub-default", "connected_account_id": "ca_h",
                    "version": "20261116_01"}
    api.add("POST", f"{API}/tools/execute/HUBSPOT_LIST_CONTACTS",
            {"data": {}, "successful": False, "error": "Rate limited"})
    with pytest.raises(HubError) as e:
        await cx.execute("cx_hubspot", "hubspot_list_contacts", {})
    assert "Rate limited" in e.value.message


async def test_no_auth_app_runs_without_connection(cx, api):
    api.add("GET", f"{API}/tools", {"items": [{"slug": "OPENWEATHER_GET_TOP", "input_parameters":
                                               {"type": "object", "properties": {}, "required": []}}]})
    api.add("POST", f"{API}/tools/execute/OPENWEATHER_GET_TOP", {"data": {"ids": [1]}, "successful": True})
    out = await cx.execute("cx_openweather", "openweather_get_top", {})
    assert out["output"] == {"ids": [1]} and out["connection_id"] is None
    assert "connected_account_id" not in body(api.last("POST", f"{API}/tools/execute/OPENWEATHER_GET_TOP"))


async def test_connect_dynamic_app(cx, api):
    await cx.composio_catalog.refresh()
    api.add("GET", f"{API}/auth_configs", {"items": [{"id": "ac_hub", "status": "ENABLED"}]})
    api.add("POST", f"{API}/connected_accounts/link", {"redirect_url": "https://connect.composio.dev/link/x",
                                                        "connected_account_id": "ca_h"}, status=201)
    integ = await cx.resolve("cx_hubspot")
    assert cx.composio.uses_composio(integ)
    url = await cx.oauth.start_composio(integ)
    assert url == "https://connect.composio.dev/link/x"
    assert api.last("GET", f"{API}/auth_configs").url.params["toolkit_slug"] == "hubspot"
    state = parse_qs(urlparse(body(api.last("POST", f"{API}/connected_accounts/link"))["callback_url"]).query)["state"][0]
    api.add("GET", f"{API}/connected_accounts/ca_h", {"status": "ACTIVE", "toolkit": {"slug": "HUBSPOT"},
                                                      "user_id": "linkhub-default"})
    res = await cx.oauth.composio_callback(state, "success", "ca_h")
    assert res["integration_id"] == "cx_hubspot"
    items = {i["integration_id"]: i for i in cx.list_integrations(connected_only=True)["items"]}
    assert items["cx_hubspot"]["via"] == "composio"


async def test_without_key_catalog_is_empty(ihub, api):
    assert await ihub.composio_catalog.refresh() == 0
    with pytest.raises(HubError):
        await ihub.resolve("cx_hubspot")


def test_dynamic_app_page_offers_connect(settings):
    import re
    from dataclasses import replace

    import httpx
    from fastapi.testclient import TestClient

    from app.core.hub import build_hub
    from app.main import create_app

    from .test_composio_catalog import TOOLKITS, TOOLS  # noqa: F401 (mismo módulo)

    api = Router()
    api.add("GET", f"{API}/toolkits", TOOLKITS)
    api.add("GET", f"{API}/tools", TOOLS)
    hub = build_hub(settings, http=httpx.AsyncClient(transport=httpx.MockTransport(api)))
    hub.apps.save("composio", "", "", {"api_key": "ck"})
    app = create_app(settings, hub)
    with TestClient(app, base_url="https://linkhub.test") as c:
        p = c.get("/login")
        c.post("/login", data={"username": "admin", "password": "admin-pass",
                               "csrf_token": re.search(r'name="csrf_token" value="([^"]+)"', p.text).group(1)})
        page = c.get("/integrations/cx_hubspot").text
        assert "Iniciar sesión con HubSpot" in page and "por Composio" in page
        assert 'href="/connect/cx_hubspot?next=/composio"' in c.get("/composio").text
