"""Recetas para conectar los clientes MCP más usados al servidor MCP de LinkHub (sección Instalar).

Cada receta se arma con la URL y la API key reales, para copiar y pegar. Los JSON se generan con json.dumps
(y el TOML/YAML con escape propio), así una clave con caracteres raros nunca rompe el archivo.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

HEADER = "x-linkhub-api-key"


@dataclass(frozen=True)
class Snippet:
    label: str
    code: str
    lang: str = "json"  # json | toml | yaml | shell | python


@dataclass(frozen=True)
class McpClient:
    id: str
    name: str
    kind: str  # Agente | Escritorio | Editor/IDE | Terminal | Herramienta
    where: str  # dónde va la configuración
    snippets: list[Snippet]
    notes: list[str] = field(default_factory=list)
    open: bool = False  # desplegado por defecto


def _j(obj) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False)


def _q(s: str) -> str:
    """Comillas dobles válidas en TOML/YAML/shell para la URL o la clave."""
    return json.dumps(s, ensure_ascii=False)


def build_clients(url: str, key: str) -> list[McpClient]:
    h = {HEADER: key}
    node_ca = ("Si el panel usa la CA interna de Caddy, exportá NODE_EXTRA_CA_CERTS=/ruta/a/root.crt antes de abrir "
               "el cliente (o confiá el certificado en el sistema).")
    return [
        McpClient(
            "hermes", "Hermes Agent", "Agente", "~/.hermes/config.yaml, bajo mcp_servers", open=True,
            snippets=[Snippet("config.yaml", "\n".join([
                "mcp_servers:",
                "  linkhub:",
                f"    url: {_q(url)}",
                "    headers:",
                f"      {HEADER}: {_q(key)}",
                "    timeout: 180",
                "    connect_timeout: 60",
            ]), "yaml")],
            notes=["Después ejecutá /reload-mcp (o reiniciá el gateway)."],
        ),
        McpClient(
            "claude-code", "Claude Code", "Terminal", "Comando de una línea (alcance de usuario)", open=True,
            snippets=[Snippet("Terminal",
                              f"claude mcp add --transport http --scope user linkhub {url} "
                              f"--header {_q(HEADER + ': ' + key)}", "shell")],
            notes=["Verificalo con `claude mcp list` o con /mcp dentro de una sesión.",
                   "Sin --scope user queda solo para el proyecto actual."],
        ),
        McpClient(
            "claude-desktop", "Claude Desktop", "Escritorio",
            "claude_desktop_config.json — Configuración → Desarrollador → Editar configuración",
            snippets=[Snippet("claude_desktop_config.json", _j({"mcpServers": {"linkhub": {
                "command": "npx",
                "args": ["-y", "mcp-remote", url, "--header", f"{HEADER}:${{LINKHUB_KEY}}"],
                "env": {"LINKHUB_KEY": key},
            }}}))],
            notes=["Claude Desktop solo acepta servidores remotos con OAuth desde \"Conectores\"; con API key se "
                   "usa el puente mcp-remote (necesita Node.js 18+).",
                   "La clave va en env y sin espacio después de los dos puntos: así se evita un bug de Windows "
                   "con los argumentos.",
                   "Reiniciá Claude Desktop por completo después de guardar.",
                   node_ca],
        ),
        McpClient(
            "cursor", "Cursor", "Editor/IDE",
            "~/.cursor/mcp.json (global) o .cursor/mcp.json (proyecto)",
            snippets=[Snippet("mcp.json", _j({"mcpServers": {"linkhub": {"url": url, "headers": h}}}))],
            notes=["Revisalo en Settings → MCP: tiene que aparecer en verde con las herramientas linkhub_*."],
        ),
        McpClient(
            "vscode", "VS Code (GitHub Copilot)", "Editor/IDE",
            ".vscode/mcp.json en el proyecto, o MCP: Open User Configuration",
            snippets=[
                Snippet(".vscode/mcp.json", _j({"servers": {"linkhub": {"type": "http", "url": url,
                                                                         "headers": h}}})),
                Snippet("O desde la terminal", "code --add-mcp " + _q(json.dumps(
                    {"name": "linkhub", "type": "http", "url": url, "headers": h})), "shell"),
            ],
            notes=["Usalo desde el chat de Copilot en modo Agent."],
        ),
        McpClient(
            "windsurf", "Windsurf", "Editor/IDE", "~/.codeium/windsurf/mcp_config.json",
            snippets=[Snippet("mcp_config.json", _j({"mcpServers": {"linkhub": {"serverUrl": url,
                                                                               "headers": h}}}))],
            notes=["Ojo: Windsurf usa serverUrl, no url. Después tocá Refresh en el panel MCP de Cascade."],
        ),
        McpClient(
            "codex", "OpenAI Codex (CLI e IDE)", "Terminal", "~/.codex/config.toml",
            snippets=[Snippet("config.toml", "\n".join([
                "[mcp_servers.linkhub]",
                f"url = {_q(url)}",
                f"http_headers = {{ {_q(HEADER)} = {_q(key)} }}",
                "tool_timeout_sec = 180",
            ]), "toml")],
            notes=["La extensión de Codex para VS Code usa el mismo archivo.",
                   "Para no dejar la clave en el archivo: env_http_headers = { \"x-linkhub-api-key\" = "
                   "\"LINKHUB_KEY\" } y exportá LINKHUB_KEY."],
        ),
        McpClient(
            "gemini", "Gemini CLI", "Terminal", "~/.gemini/settings.json (o .gemini/settings.json del proyecto)",
            snippets=[
                Snippet("settings.json", _j({"mcpServers": {"linkhub": {"httpUrl": url, "headers": h,
                                                                         "timeout": 180000}}})),
                Snippet("O desde la terminal",
                        f"gemini mcp add --transport http --scope user linkhub {url} "
                        f"--header {_q(HEADER + ': ' + key)}", "shell"),
            ],
            notes=["Gemini CLI usa httpUrl para streamable HTTP (url es para SSE). Revisalo con /mcp."],
        ),
        McpClient(
            "zed", "Zed", "Editor/IDE", "~/.config/zed/settings.json, dentro de context_servers",
            snippets=[Snippet("settings.json", _j({"context_servers": {"linkhub": {"url": url,
                                                                                  "headers": h}}}))],
            notes=["Fusioná el bloque con tu settings.json existente; el estado aparece en el panel del Agente."],
        ),
        McpClient(
            "cline", "Cline", "Editor/IDE", "Cline → MCP Servers → Configure → cline_mcp_settings.json",
            snippets=[Snippet("cline_mcp_settings.json", _j({"mcpServers": {"linkhub": {
                "type": "streamableHttp", "url": url, "headers": h, "disabled": False, "timeout": 180}}}))],
        ),
        McpClient(
            "roo", "Roo Code", "Editor/IDE", ".roo/mcp.json (proyecto) o Settings → MCP → Edit Global MCP",
            snippets=[Snippet("mcp.json", _j({"mcpServers": {"linkhub": {
                "type": "streamable-http", "url": url, "headers": h}}}))],
        ),
        McpClient(
            "continue", "Continue", "Editor/IDE", ".continue/mcpServers/linkhub.yaml",
            snippets=[Snippet("linkhub.yaml", "\n".join([
                "name: LinkHub",
                "version: 0.0.1",
                "schema: v1",
                "mcpServers:",
                "  - name: linkhub",
                "    type: streamable-http",
                f"    url: {_q(url)}",
                "    requestOptions:",
                "      headers:",
                f"        {HEADER}: {_q(key)}",
            ]), "yaml")],
            notes=["Las herramientas MCP solo se usan en modo Agent."],
        ),
        McpClient(
            "opencode", "OpenCode", "Terminal", "opencode.json (proyecto) o ~/.config/opencode/opencode.json",
            snippets=[Snippet("opencode.json", _j({"$schema": "https://opencode.ai/config.json", "mcp": {
                "linkhub": {"type": "remote", "url": url, "headers": h, "enabled": True}}}))],
        ),
        McpClient(
            "goose", "Goose", "Agente", "~/.config/goose/config.yaml, bajo extensions",
            snippets=[Snippet("config.yaml", "\n".join([
                "extensions:",
                "  linkhub:",
                "    enabled: true",
                "    name: linkhub",
                "    type: streamable_http",
                f"    uri: {_q(url)}",
                "    headers:",
                f"      {HEADER}: {_q(key)}",
                "    timeout: 300",
            ]), "yaml")],
            notes=["También se puede cargar con `goose configure` → Add Extension → Remote Extension "
                   "(Streamable HTTP)."],
        ),
        McpClient(
            "lmstudio", "LM Studio", "Escritorio", "Program → Install → Edit mcp.json",
            snippets=[Snippet("mcp.json", _j({"mcpServers": {"linkhub": {"url": url, "headers": h}}}))],
            notes=["Requiere LM Studio 0.3.17 o superior y un modelo con soporte de herramientas."],
        ),
        McpClient(
            "mcp-remote", "Cualquier cliente solo stdio (puente mcp-remote)", "Herramienta",
            "Para clientes que solo saben lanzar comandos locales",
            snippets=[Snippet("Comando del servidor",
                              f"npx -y mcp-remote {url} --header {_q(HEADER + ':' + key)}", "shell")],
            notes=["Usalo como command/args en cualquier cliente con soporte de stdio.", node_ca],
        ),
        McpClient(
            "inspector", "MCP Inspector (para probar)", "Herramienta", "Interfaz web local de depuración",
            snippets=[Snippet("Terminal", "npx @modelcontextprotocol/inspector", "shell")],
            notes=[f"Transport: Streamable HTTP · URL: {url} · en Authentication agregá el header "
                   f"{HEADER} con tu API key. Ideal para ver las herramientas y probar llamadas."],
        ),
        McpClient(
            "python", "Python (SDK oficial de MCP)", "Herramienta", "Para scripts y agentes propios",
            snippets=[Snippet("cliente.py", "\n".join([
                "import asyncio",
                "from mcp import ClientSession",
                "from mcp.client.streamable_http import streamablehttp_client",
                "",
                "async def main():",
                f"    async with streamablehttp_client({_q(url)}, headers={{{_q(HEADER)}: {_q(key)}}}) as (r, w, _):",
                "        async with ClientSession(r, w) as s:",
                "            await s.initialize()",
                "            print([t.name for t in (await s.list_tools()).tools])",
                "",
                "asyncio.run(main())",
            ]), "python")],
            notes=["pip install mcp"],
        ),
    ]


UNSUPPORTED_NOTE = ("ChatGPT (conectores/Developer mode) y los conectores web de Claude.ai necesitan una URL pública "
                    "con OAuth: no funcionan con API key ni con un dominio interno como este.")
