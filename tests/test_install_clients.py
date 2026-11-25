"""Recetas de la sección Instalar: cada cliente MCP recibe la URL y la clave y produce config válida."""

import json
import tomllib

import pytest
import yaml

from app.web.mcp_clients import HEADER, build_clients

URL = "https://casita.linkhub/mcp"
KEY = 'lhk_te"st\\clave'  # comillas y barra: el escape no puede romper ningún formato


@pytest.fixture(scope="module")
def clients():
    return build_clients(URL, KEY)


def test_covers_the_popular_clients(clients):
    ids = {c.id for c in clients}
    assert {"hermes", "claude-code", "claude-desktop", "cursor", "vscode", "windsurf", "codex", "gemini",
            "zed", "cline", "roo", "continue", "opencode", "goose", "lmstudio"} <= ids
    assert len(ids) == len(clients)  # ids únicos (se usan como anclas HTML)


def _walk(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k, v
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def test_every_snippet_parses_and_carries_url_and_key(clients):
    for c in clients:
        for sn in c.snippets:
            if sn.lang == "json":
                data = json.loads(sn.code)
            elif sn.lang == "toml":
                data = tomllib.loads(sn.code)
            elif sn.lang == "yaml":
                data = yaml.safe_load(sn.code)
            else:
                assert URL in sn.code or c.id == "inspector", (c.id, sn.label)
                continue
            pairs = list(_walk(data))
            assert any(v == URL for _, v in pairs) or URL in json.dumps(data), (c.id, sn.label)
            has_key = any(k == HEADER and v == KEY for k, v in pairs) or any(
                isinstance(v, dict) and v.get("LINKHUB_KEY") == KEY for _, v in pairs)
            assert has_key, (c.id, sn.label)


def test_specific_field_names(clients):
    by = {c.id: json.loads(c.snippets[0].code) if c.snippets[0].lang == "json" else c.snippets[0].code
          for c in clients}
    assert by["windsurf"]["mcpServers"]["linkhub"]["serverUrl"] == URL
    assert by["gemini"]["mcpServers"]["linkhub"]["httpUrl"] == URL
    assert by["vscode"]["servers"]["linkhub"]["type"] == "http"
    assert by["zed"]["context_servers"]["linkhub"]["url"] == URL
    assert by["opencode"]["mcp"]["linkhub"]["type"] == "remote"
    assert tomllib.loads(by["codex"])["mcp_servers"]["linkhub"]["http_headers"][HEADER] == KEY
    assert by["claude-desktop"]["mcpServers"]["linkhub"]["args"][:3] == ["-y", "mcp-remote", URL]
