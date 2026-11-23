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
    }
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
                assert {i["integration_id"] for i in data["items"]} == {"linkedin", "instagram", "github"}
                res = await session.call_tool("linkhub_execute", {"integration_id": "github", "action_id": "get_me"})
                err = json.loads(res.content[0].text)
                assert err["error"]["code"] == "not_connected"
                res = await session.call_tool("linkhub_connect_app", {"integration_id": "linkedin"})
                assert json.loads(res.content[0].text)["connect_url"].endswith("/connect/linkedin")
    anyio.run(run)


def test_panel_login_and_pages(server):
    with httpx.Client(base_url=server, follow_redirects=True) as c:
        r = c.get("/")
        assert "Contraseña del panel" in r.text
        token = re.search(r'name="csrf_token" value="([^"]+)"', r.text).group(1)
        bad = c.post("/login", data={"password": "nope", "csrf_token": token})
        assert "Contraseña incorrecta" in bad.text
        token = re.search(r'name="csrf_token" value="([^"]+)"', bad.text).group(1)
        ok = c.post("/login", data={"password": "e2e-admin", "csrf_token": token})
        assert "Integraciones" in ok.text and "x-linkhub-api-key" in ok.text
        page = c.get("/integrations/linkedin")
        assert "/oauth/callback/linkedin" in page.text
        token = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        saved = c.post("/integrations/linkedin/app", data={"client_id": "abc", "client_secret": "s3cr3t", "csrf_token": token})
        assert "guardadas" in saved.text and "s3cr3t" not in saved.text
        redirect = c.get("/connect/linkedin", follow_redirects=False)
        assert redirect.status_code == 303
        assert redirect.headers["location"].startswith("https://www.linkedin.com/oauth/v2/authorization?")
        assert "client_id=abc" in redirect.headers["location"]
        # sin CSRF no se puede borrar ni guardar nada
        nocsrf = c.post("/integrations/linkedin/app", data={"client_id": "evil", "client_secret": "x"})
        assert c.get("/integrations/linkedin").text.count('value="abc"') == 1
        assert c.get("/executions").status_code == 200
