"""Prueba de punta a punta: levanta LinkHub con uvicorn y le habla por MCP (streamable HTTP) y por el panel."""

import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import anyio
import httpx
import pytest
from cryptography.fernet import Fernet
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

ROOT = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    port = _free_port()
    env = {
        **os.environ,
        "LINKHUB_SECRET_KEY": Fernet.generate_key().decode(),
        "LINKHUB_API_KEY": "e2e-key",
        "LINKHUB_ADMIN_PASSWORD": "e2e-admin",
        "LINKHUB_BASE_URL": f"http://127.0.0.1:{port}",
        "LINKHUB_DATA_DIR": str(tmp_path_factory.mktemp("data")),
        "LINKHUB_LINKEDIN_CLIENT_ID": "abc",
        "LINKHUB_LINKEDIN_CLIENT_SECRET": "s3cr3t",
    }
    if os.environ.get("LINKHUB_TEST_DATABASE_URL"):
        from .conftest import fresh_db_url
        env["DATABASE_URL"] = fresh_db_url()
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:create_app", "--factory", "--host", "127.0.0.1", "--port", str(port)],
        cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(f"{base}/healthz", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        proc.kill()
        raise RuntimeError(proc.stdout.read().decode())
    yield base
    proc.terminate()
    proc.wait(10)


def test_mcp_requires_api_key(server):
    r = httpx.post(f"{server}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r.status_code == 401


def test_mcp_tools_over_streamable_http(server):
    async def run():
        http = httpx.AsyncClient(headers={"x-linkhub-api-key": "e2e-key"}, timeout=30)
        async with http, streamable_http_client(f"{server}/mcp", http_client=http) as (r, w, _):
            async with ClientSession(r, w) as session:
                await session.initialize()
                tools = {t.name for t in (await session.list_tools()).tools}
                assert {"linkhub_list_integrations", "linkhub_execute", "linkhub_get_action",
                        "linkhub_connect_app", "linkhub_get_execution"} <= tools
                res = await session.call_tool("linkhub_list_integrations", {})
                data = json.loads(res.content[0].text)
                assert {"linkedin", "instagram", "github"} <= {i["integration_id"] for i in data["items"]}
                res = await session.call_tool("linkhub_execute", {"integration_id": "github", "action_id": "get_me"})
                err = json.loads(res.content[0].text)
                assert err["error"]["code"] == "not_connected"
                res = await session.call_tool("linkhub_connect_app", {"integration_id": "linkedin"})
                assert json.loads(res.content[0].text)["connect_url"].endswith("/connect/linkedin")
    anyio.run(run)


def _csrf(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def _login(c: httpx.Client) -> httpx.Response:
    r = c.get("/")
    assert "Usuario o email" in r.text and "¿Olvidaste la contraseña?" in r.text
    return c.post("/login", data={"username": "admin", "password": "e2e-admin", "csrf_token": _csrf(r.text)})


def test_panel_login_and_pages(server):
    with httpx.Client(base_url=server, follow_redirects=True) as c:
        r = c.get("/")
        bad = c.post("/login", data={"username": "admin", "password": "nope", "csrf_token": _csrf(r.text)})
        assert "Usuario o contraseña incorrectos" in bad.text
        ok = c.post("/login", data={"username": "admin", "password": "e2e-admin", "csrf_token": _csrf(bad.text)})
        assert "Conexiones" in ok.text and 'id="app-search"' in ok.text
        assert "/integrations/gmail" in ok.text and "Pronto" in ok.text

        # LinkedIn está definido por variables de entorno: se muestra, pero no se edita ni se filtra el secret
        li = c.get("/settings/providers/linkedin").text
        assert "Definida en el servidor" in li and 'name="client_secret"' not in li and "s3cr3t" not in li
        # proveedor configurado: "+" va directo al login de LinkedIn
        assert 'href="/connect/linkedin?next=/"' in ok.text
        redirect = c.get("/connect/linkedin?next=/", follow_redirects=False)
        assert redirect.status_code == 303
        assert redirect.headers["location"].startswith("https://www.linkedin.com/oauth/v2/authorization?")
        assert "client_id=abc" in redirect.headers["location"]

        # Google sin configurar: "+" lleva a configurar la app desde el panel y después vuelve a la app
        to_settings = c.get("/connect/gmail")
        assert to_settings.url.path == "/settings/providers/google"
        assert "/oauth/callback/google" in to_settings.text and 'type="password"' in to_settings.text
        saved = c.post("/settings/providers/google", data={"client_id": "gcid", "client_secret": "gsecret",
                                                            "csrf_token": _csrf(to_settings.text)})
        assert saved.url.path == "/integrations/gmail" and "guardado" in saved.text
        assert "gsecret" not in c.get("/settings/providers/google").text  # el secret no se vuelve a mostrar
        go = c.get("/connect/gmail", follow_redirects=False)
        assert go.headers["location"].startswith("https://accounts.google.com/o/oauth2/v2/auth?")
        assert "client_id=gcid" in go.headers["location"]
        # sin CSRF no se pisa nada
        c.post("/settings/providers/google", data={"client_id": "evil", "client_secret": "x"})
        assert 'value="gcid"' in c.get("/settings/providers/google").text

        # datos públicos
        pub = c.get("/public")
        assert "Wikipedia" in pub.text and "/integrations/open_meteo" in pub.text
        assert "conectores funcionan sin login" in ok.text
        wiki = c.get("/integrations/wikipedia").text
        assert "no hace falta conectar nada" in wiki and "Cuentas conectadas" not in wiki
        assert "/integrations/wikipedia" not in c.get("/").text.split("conectores funcionan sin login")[1]

        assert c.get("/settings").status_code == 200
        assert c.get("/logs").status_code == 200
        assert c.get("/executions").url.path == "/logs"
        icon = c.get("/icons/gmail.svg")
        assert icon.status_code == 200 and icon.headers["content-type"].startswith("image/svg+xml")
        assert "content-security-policy" in c.get("/").headers


def test_api_keys_from_panel(server):
    with httpx.Client(base_url=server, follow_redirects=True) as c:
        _login(c)
        page = c.get("/install")
        assert "x-linkhub-api-key" in page.text and "claude mcp add" in page.text
        for name in ("Cursor", "VS Code", "Windsurf", "Codex", "Gemini CLI", "Claude Desktop", "Zed", "Goose"):
            assert name in page.text, name
        created = c.post("/install/keys", data={"name": "test", "csrf_token": _csrf(page.text)})
        key = re.search(r'id="new-key">([^<]+)<', created.text).group(1)
        assert key.startswith("lhk_")
        assert created.text.count(key) >= 10  # las recetas de los clientes ya vienen con la clave
        assert key not in c.get("/install").text  # se muestra una sola vez
        ok = httpx.post(f"{server}/mcp", headers={"x-linkhub-api-key": key, "accept": "application/json, text/event-stream"},
                        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert ok.status_code == 200
        key_id = re.findall(r'/install/keys/(\d+)/revoke', created.text)[-1]
        c.post(f"/install/keys/{key_id}/revoke", data={"csrf_token": _csrf(created.text)})
        denied = httpx.post(f"{server}/mcp", headers={"x-linkhub-api-key": key},
                            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert denied.status_code == 401


def test_readyz(server):
    assert httpx.get(f"{server}/readyz").json() == {"status": "ready"}
