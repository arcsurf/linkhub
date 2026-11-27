"""Catálogo completo de Composio como integraciones dinámicas de LinkHub ("cx_<toolkit>").

- Se lista con GET /toolkits (cacheado). Se omiten las apps que LinkHub ya tiene nativas (esas usan el modo de
  conexión Composio por proveedor) y las que piden API key (su configuración en Composio no está documentada).
- Las acciones son las herramientas de Composio del toolkit (GET /tools), cargadas la primera vez y cacheadas.
  side_effect se infiere del nombre: lo que no es claramente de lectura se trata como escritura (exige confirm=true).
- Se ejecutan con POST /tools/execute/{tool} usando la cuenta conectada (o sin cuenta si la app no requiere login).
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from ...sdk import Action, ActionContext, ActionError, AuthExpired, Integration
from ..registry import Registry
from ..tenancy import current_tenant
from .composio import API, ComposioService

log = logging.getLogger("linkhub")
PREFIX = "cx_"
TOOLKITS_TTL = 6 * 3600
TOOLS_TTL = 3600
READ_WORDS = ("GET", "LIST", "SEARCH", "FETCH", "FIND", "READ", "RETRIEVE", "QUERY", "LOOKUP", "DESCRIBE", "COUNT",
              "CHECK", "VIEW", "EXPORT", "DOWNLOAD")
DELETE_WORDS = ("DELETE", "REMOVE", "DESTROY", "ARCHIVE", "TRASH", "PURGE", "REVOKE", "UNSUBSCRIBE")
# Apps de Composio que LinkHub ya cubre con integraciones nativas aunque el slug no coincida.
NATIVE_EQUIVALENTS = {"twitter", "x", "instagram", "facebook", "reddit", "discord", "discordbot", "trello", "telegram",
                      "threads", "giphy", "googleforms", "googlecontacts", "googlemaps", "sharepoint_graph"}


def _is_deprecated(value: Any) -> bool:
    # Composio manda "deprecated" como objeto con metadatos (p. ej. {"toolkitId": ...}); solo cuenta un flag explícito.
    if isinstance(value, dict):
        return value.get("is_deprecated") is True
    return value is True


def side_effect_for(tool_slug: str, tags: list[str] | None = None) -> str:
    hints = {str(t) for t in tags or []}
    if "destructiveHint" in hints:
        return "delete"
    if "readOnlyHint" in hints and not hints & {"updateHint", "destructiveHint"}:
        return "read"
    words = set(re.split(r"[_\W]+", tool_slug.upper()))
    if words & set(DELETE_WORDS):
        return "delete"
    if words & set(READ_WORDS) and not words & {"CREATE", "SEND", "UPDATE", "POST", "ADD", "SET", "UPLOAD", "MOVE",
                                                 "REPLY", "INVITE", "SHARE", "PUBLISH", "EXECUTE", "RUN"}:
        return "read"
    return "write"


def _schema(params: Any) -> dict[str, Any]:
    if isinstance(params, dict) and params.get("type") == "object":
        props = params.get("properties") if isinstance(params.get("properties"), dict) else {}
        required = [r for r in params.get("required") or [] if r in props]
        return {**params, "properties": props, "required": required}
    return {"type": "object", "properties": {}, "required": []}


class ComposioCatalog:
    def __init__(self, composio: ComposioService, registry: Registry):
        self.composio, self.registry = composio, registry
        self._toolkits: dict[str, dict[str, Any]] = {}
        self._toolkits_at = 0.0
        self._integrations: dict[str, Integration] = {}
        self._tools_at: dict[str, float] = {}
        registry.fallback = self.get  # Registry.get busca acá lo que no es nativo

    # ------------------------------------------------------------------ toolkits
    def _native_slugs(self) -> set[str]:
        native = {i.composio_toolkit.lower() for i in self.registry.integrations.values() if i.composio_toolkit}
        return native | {i.id.replace("_", "") for i in self.registry.integrations.values()} | NATIVE_EQUIVALENTS

    async def refresh(self, force: bool = False) -> int:
        if not self.composio.enabled():
            self._toolkits, self._integrations = {}, {}
            return 0
        if not force and self._toolkits and time.time() - self._toolkits_at < TOOLKITS_TTL:
            return len(self._toolkits)
        native = self._native_slugs()
        items: list[dict[str, Any]] = []
        cursor = None
        for _ in range(10):
            params: dict[str, Any] = {"limit": 1000, "sort_by": "usage"}
            if cursor:
                params["cursor"] = cursor
            page = await self.composio._req("GET", "/toolkits", params=params)
            items += page.get("items", [])
            cursor = page.get("next_cursor")
            if not cursor:
                break
        toolkits = {}
        for t in items:
            slug = str(t.get("slug") or "").lower()
            if not slug or slug.replace("_", "") in native or slug in native or _is_deprecated(t.get("deprecated")):
                continue
            managed = [s for s in t.get("composio_managed_auth_schemes") or [] if "OAUTH" in str(s).upper()]
            toolkits[slug] = {"slug": slug, "name": t.get("name") or slug, "no_auth": bool(t.get("no_auth")),
                              "managed": bool(managed),
                              "description": (t.get("meta") or {}).get("description") or "",
                              "logo": (t.get("meta") or {}).get("logo"),
                              "tools_count": (t.get("meta") or {}).get("tools_count"),
                              "categories": [c.get("name") if isinstance(c, dict) else str(c)
                                             for c in (t.get("meta") or {}).get("categories") or []]}
        self._toolkits, self._toolkits_at = toolkits, time.time()
        self._integrations = {k: v for k, v in self._integrations.items() if k[len(PREFIX):] in toolkits}
        log.info("Composio: %d apps en el catálogo", len(toolkits))
        return len(toolkits)

    def toolkits(self) -> list[dict[str, Any]]:
        return sorted(self._toolkits.values(), key=lambda t: t["name"].lower())

    def toolkit(self, slug: str) -> dict[str, Any] | None:
        return self._toolkits.get(slug)

    @staticmethod
    def is_dynamic(integration_id: str) -> bool:
        return (integration_id or "").startswith(PREFIX)

    def available(self, t: dict[str, Any]) -> bool:
        return t["no_auth"] or t["managed"]

    # ------------------------------------------------------------------ integraciones dinámicas
    def get(self, integration_id: str) -> Integration | None:
        iid = (integration_id or "").strip().lower()
        if not iid.startswith(PREFIX):
            return None
        if iid in self._integrations:
            return self._integrations[iid]
        t = self._toolkits.get(iid[len(PREFIX):])
        if not t or not self.available(t):
            return None
        integ = Integration(
            id=iid, name=t["name"], description=(t["description"] or f"{t['name']} vía Composio")[:300],
            auth_type="none" if t["no_auth"] else "oauth2", actions={}, category="other", color="#6D28D9",
            composio_toolkit=t["slug"], keywords=["composio"] + [c for c in t["categories"] if c],
            setup_notes="App del catálogo de Composio: se conecta y se ejecuta a través de Composio; el token queda "
                        "en Composio.")
        self._integrations[iid] = integ
        return integ

    async def ensure_actions(self, integ: Integration) -> Integration:
        if not self.is_dynamic(integ.id):
            return integ
        if integ.actions and time.time() - self._tools_at.get(integ.id, 0) < TOOLS_TTL:
            return integ
        tools: list[dict[str, Any]] = []
        cursor = None
        for _ in range(5):
            params: dict[str, Any] = {"toolkit_slug": integ.composio_toolkit, "limit": 1000}
            if cursor:
                params["cursor"] = cursor
            page = await self.composio._req("GET", "/tools", params=params)
            tools += page.get("items", [])
            cursor = page.get("next_cursor")
            if not cursor:
                break
        actions: dict[str, Action] = {}
        for tool in tools:
            if tool.get("is_deprecated") is True or _is_deprecated(tool.get("deprecated")):
                continue
            slug = str(tool.get("slug") or "")
            if not slug:
                continue
            actions[slug.lower()] = Action(
                slug.lower(), (tool.get("description") or tool.get("name") or slug)[:1000],
                side_effect_for(slug, tool.get("tags")), _schema(tool.get("input_parameters")),
                self._handler(slug, integ.auth_type == "none", tool.get("version")))
        integ.actions = actions
        self._tools_at[integ.id] = time.time()
        return integ

    def _handler(self, tool_slug: str, no_auth: bool, version: str | None = None):
        async def run(ctx: ActionContext, data: dict[str, Any]) -> Any:
            body: dict[str, Any] = {"arguments": data, "user_id": self.composio.user_id(current_tenant())}
            if version:
                body["version"] = version
            if not no_auth:
                body["connected_account_id"] = ctx.credentials.get("connected_account_id")
            resp = await ctx.http.post(f"{API}/tools/execute/{tool_slug}", json=body,
                                       headers={"x-api-key": self.composio.api_key()})
            if resp.status_code in (401, 403):
                raise AuthExpired(f"Composio rechazó el pedido ({resp.status_code})", status=resp.status_code,
                                  details=resp.text[:500])
            if resp.status_code == 422:
                raise AuthExpired("La cuenta conectada en Composio no está activa: reconectala", status=422,
                                  details=resp.text[:500])
            if not resp.is_success:
                raise ActionError(f"Composio respondió {resp.status_code}", status=resp.status_code,
                                  details=resp.text[:1000], retryable=resp.status_code in (408, 429, 500, 502, 503))
            out = resp.json()
            if not out.get("successful", True) or out.get("error"):
                raise ActionError(f"{tool_slug}: {out.get('error') or 'falló'}", details=out.get("data"))
            return out.get("data")
        return run
