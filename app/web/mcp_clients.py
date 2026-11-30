"""Recetas para conectar los clientes MCP más usados al servidor MCP de LinkHub (sección Instalar).

Cada receta se arma con la URL y la API key reales, para copiar y pegar. Los JSON se generan con json.dumps
(y el TOML/YAML con escape propio), así una clave con caracteres raros nunca rompe el archivo.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from .i18n import N_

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
    kind: str  # Agent | Desktop | Editor/IDE | Terminal | Tool (en inglés: el panel los traduce)
    where: str  # dónde va la configuración (en inglés, se traduce)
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
    node_ca = N_("If the panel uses Caddy's internal CA, export NODE_EXTRA_CA_CERTS=/path/to/root.crt before opening the client (or trust the certificate system-wide).")
    return [
        McpClient(
            "hermes", "Hermes Agent", "Agent", N_("~/.hermes/config.yaml, under mcp_servers"), open=True,
            snippets=[Snippet("config.yaml", "\n".join([
                "mcp_servers:",
                "  linkhub:",
                f"    url: {_q(url)}",
                "    headers:",
                f"      {HEADER}: {_q(key)}",
                "    timeout: 180",
                "    connect_timeout: 60",
            ]), "yaml")],
            notes=[N_("Then run /reload-mcp (or restart the gateway).")],
        ),
        McpClient(
            "claude-code", "Claude Code", "Terminal", N_("One-line command (user scope)"), open=True,
            snippets=[Snippet("Terminal",
                              f"claude mcp add --transport http --scope user linkhub {url} "
                              f"--header {_q(HEADER + ': ' + key)}", "shell")],
            notes=[N_("Check it with `claude mcp list` or with /mcp inside a session."),
                   N_("Without --scope user it only applies to the current project.")],
        ),
        McpClient(
            "claude-desktop", "Claude Desktop", "Desktop",
            N_("claude_desktop_config.json — Settings → Developer → Edit Config"),
            snippets=[Snippet("claude_desktop_config.json", _j({"mcpServers": {"linkhub": {
                "command": "npx",
                "args": ["-y", "mcp-remote", url, "--header", f"{HEADER}:${{LINKHUB_KEY}}"],
                "env": {"LINKHUB_KEY": key},
            }}}))],
            notes=[N_("Claude Desktop only accepts remote servers with OAuth from \"Connectors\"; with an API key, the mcp-remote bridge is used (needs Node.js 18+)."),
                   N_("The key goes in env and with no space after the colon: this avoids a Windows bug with the arguments."),
                   N_("Fully restart Claude Desktop after saving."),
                   node_ca],
        ),
        McpClient(
            "cursor", "Cursor", "Editor/IDE",
            N_("~/.cursor/mcp.json (global) or .cursor/mcp.json (project)"),
            snippets=[Snippet("mcp.json", _j({"mcpServers": {"linkhub": {"url": url, "headers": h}}}))],
            notes=[N_("Check it in Settings → MCP: it must show up green with the linkhub_* tools.")],
        ),
        McpClient(
            "vscode", "VS Code (GitHub Copilot)", "Editor/IDE",
            N_(".vscode/mcp.json in the project, or MCP: Open User Configuration"),
            snippets=[
                Snippet(".vscode/mcp.json", _j({"servers": {"linkhub": {"type": "http", "url": url,
                                                                         "headers": h}}})),
                Snippet(N_("Or from the terminal"), "code --add-mcp " + _q(json.dumps(
                    {"name": "linkhub", "type": "http", "url": url, "headers": h})), "shell"),
            ],
            notes=[N_("Use it from Copilot chat in Agent mode.")],
        ),
        McpClient(
            "windsurf", "Windsurf", "Editor/IDE", "~/.codeium/windsurf/mcp_config.json",
            snippets=[Snippet("mcp_config.json", _j({"mcpServers": {"linkhub": {"serverUrl": url,
                                                                               "headers": h}}}))],
            notes=[N_("Note: Windsurf uses serverUrl, not url. Then press Refresh in Cascade's MCP panel.")],
        ),
        McpClient(
            "codex", "OpenAI Codex (CLI e IDE)", "Terminal", "~/.codex/config.toml",
            snippets=[Snippet("config.toml", "\n".join([
                "[mcp_servers.linkhub]",
                f"url = {_q(url)}",
                f"http_headers = {{ {_q(HEADER)} = {_q(key)} }}",
                "tool_timeout_sec = 180",
            ]), "toml")],
            notes=[N_("The Codex extension for VS Code uses the same file."),
                   N_("To keep the key out of the file: env_http_headers = { \"x-linkhub-api-key\" = \"LINKHUB_KEY\" } and export LINKHUB_KEY.")],
        ),
        McpClient(
            "gemini", "Gemini CLI", "Terminal", N_("~/.gemini/settings.json (or the project's .gemini/settings.json)"),
            snippets=[
                Snippet("settings.json", _j({"mcpServers": {"linkhub": {"httpUrl": url, "headers": h,
                                                                         "timeout": 180000}}})),
                Snippet(N_("Or from the terminal"),
                        f"gemini mcp add --transport http --scope user linkhub {url} "
                        f"--header {_q(HEADER + ': ' + key)}", "shell"),
            ],
            notes=[N_("Gemini CLI uses httpUrl for streamable HTTP (url is for SSE). Check it with /mcp.")],
        ),
        McpClient(
            "zed", "Zed", "Editor/IDE", N_("~/.config/zed/settings.json, inside context_servers"),
            snippets=[Snippet("settings.json", _j({"context_servers": {"linkhub": {"url": url,
                                                                                  "headers": h}}}))],
            notes=[N_("Merge the block into your existing settings.json; the status shows up in the Agent panel.")],
        ),
        McpClient(
            "cline", "Cline", "Editor/IDE", "Cline → MCP Servers → Configure → cline_mcp_settings.json",
            snippets=[Snippet("cline_mcp_settings.json", _j({"mcpServers": {"linkhub": {
                "type": "streamableHttp", "url": url, "headers": h, "disabled": False, "timeout": 180}}}))],
        ),
        McpClient(
            "roo", "Roo Code", "Editor/IDE", N_(".roo/mcp.json (project) or Settings → MCP → Edit Global MCP"),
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
            notes=[N_("MCP tools are only used in Agent mode.")],
        ),
        McpClient(
            "opencode", "OpenCode", "Terminal", N_("opencode.json (project) or ~/.config/opencode/opencode.json"),
            snippets=[Snippet("opencode.json", _j({"$schema": "https://opencode.ai/config.json", "mcp": {
                "linkhub": {"type": "remote", "url": url, "headers": h, "enabled": True}}}))],
        ),
        McpClient(
            "goose", "Goose", "Agent", N_("~/.config/goose/config.yaml, under extensions"),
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
            notes=[N_("It can also be added with `goose configure` → Add Extension → Remote Extension (Streamable HTTP).")],
        ),
        McpClient(
            "lmstudio", "LM Studio", "Desktop", "Program → Install → Edit mcp.json",
            snippets=[Snippet("mcp.json", _j({"mcpServers": {"linkhub": {"url": url, "headers": h}}}))],
            notes=[N_("Requires LM Studio 0.3.17 or later and a model with tool support.")],
        ),
        McpClient(
            "mcp-remote", N_("Any stdio-only client (mcp-remote bridge)"), "Tool",
            N_("For clients that can only launch local commands"),
            snippets=[Snippet(N_("Server command"),
                              f"npx -y mcp-remote {url} --header {_q(HEADER + ':' + key)}", "shell")],
            notes=[N_("Use it as command/args in any client with stdio support."), node_ca],
        ),
        McpClient(
            "inspector", N_("MCP Inspector (for testing)"), "Tool", N_("Local web debugging interface"),
            snippets=[Snippet("Terminal", "npx @modelcontextprotocol/inspector", "shell")],
            notes=[N_("Transport: Streamable HTTP · URL: the MCP URL above · under Authentication add the x-linkhub-api-key header with your API key. Ideal for browsing the tools and testing calls.")],
        ),
        McpClient(
            "python", N_("Python (official MCP SDK)"), "Tool", N_("For your own scripts and agents"),
            snippets=[Snippet("client.py", "\n".join([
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


UNSUPPORTED_NOTE = N_("ChatGPT (connectors/Developer mode) and Claude.ai web connectors need a public URL with OAuth: they do not work with an API key or with an internal domain like this one.")
