"""Composio como modo de conexión opcional, por proveedor.

- Conectar: LinkHub crea (o reutiliza) un auth config con la app OAuth gestionada por Composio para el toolkit y
  pide un link de conexión. El usuario inicia sesión en el proveedor con esa app; Composio guarda el token.
- Ejecutar: las acciones de LinkHub no cambian. Su cliente HTTP usa ComposioTransport, que manda los pedidos a los
  dominios del proveedor por el proxy de Composio (que agrega la autenticación) y deja pasar los demás directo.
- LinkHub guarda solo el connected_account_id. El user_id que ve Composio es "linkhub-<tenant>", sin datos personales.
"""

from __future__ import annotations

import base64
import json
import logging
from typing import Any
from urllib.parse import parse_qsl

import httpx

from ...sdk import ActionError, AuthExpired, Integration
from ..db.repositories import Repository
from ..errors import HubError
from ..registry import Registry
from ..tenancy import DEFAULT_TENANT
from .provider_apps import ProviderApps

log = logging.getLogger("linkhub")
API = "https://backend.composio.dev/api/v3.1"
PROXY_SKIP_HEADERS = {"authorization", "host", "content-length", "content-type", "accept-encoding", "user-agent",
                      "connection", "cookie"}
RESPONSE_SKIP_HEADERS = {"content-length", "content-encoding", "transfer-encoding", "connection"}
DEAD_STATUSES = {"FAILED", "EXPIRED", "REVOKED", "INACTIVE"}


def _host_matches(host: str, domains: list[str]) -> bool:
    host = host.lower()
    return any(host == d or host.endswith("." + d) for d in domains)


class ComposioTransport(httpx.AsyncBaseTransport):
    """Transporte httpx que reenvía los pedidos al proveedor por el proxy de Composio."""

    def __init__(self, base: httpx.AsyncClient, api_key: str, connected_account_id: str, domains: list[str]):
        self.base, self.api_key, self.account, self.domains = base, api_key, connected_account_id, domains

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if not _host_matches(request.url.host, self.domains):
            # Otros dominios (p. ej. descargar una imagen pública): directo, sin credenciales.
            await request.aread()
            return await self.base.send(request)
        await request.aread()
        payload: dict[str, Any] = {
            "connected_account_id": self.account,
            "endpoint": str(request.url.copy_with(query=None)),
            "method": request.method,
            "parameters": [{"name": k, "value": v, "type": "query"} for k, v in request.url.params.multi_items()]
            + [{"name": k, "value": v, "type": "header"} for k, v in request.headers.items()
               if k.lower() not in PROXY_SKIP_HEADERS],
        }
        ctype = request.headers.get("content-type", "")
        if request.content:
            if "json" in ctype:
                payload["body"] = json.loads(request.content)
            elif "x-www-form-urlencoded" in ctype:
                payload["body"] = dict(parse_qsl(request.content.decode()))
            else:
                payload["binary_body"] = {"base64": base64.b64encode(request.content).decode(),
                                          "content_type": ctype or "application/octet-stream"}
        resp = await self.base.post(f"{API}/tools/execute/proxy", json=payload, headers={"x-api-key": self.api_key})
        if resp.status_code in (401, 403):
            raise AuthExpired(f"Composio rechazó el pedido ({resp.status_code}): revisá la API key o reconectá la "
                              "cuenta", status=resp.status_code, details=resp.text[:500])
        if not resp.is_success:
            raise ActionError(f"Composio respondió {resp.status_code}", status=resp.status_code,
                              details=resp.text[:1000], retryable=resp.status_code >= 500 or resp.status_code == 429)
        out = resp.json()
        headers = {k: v for k, v in (out.get("headers") or {}).items() if k.lower() not in RESPONSE_SKIP_HEADERS}
        data = out.get("data")
        if out.get("binary_data") and out["binary_data"].get("url"):
            raw = await self.base.get(out["binary_data"]["url"])
            content = raw.content
            headers["content-type"] = out["binary_data"].get("content_type") or headers.get("content-type", "")
        elif data is None:
            content = b""
        elif isinstance(data, (dict, list)):
            content = json.dumps(data).encode()
            headers["content-type"] = "application/json"
        else:
            content = str(data).encode()
        return httpx.Response(int(out.get("status") or 200), headers=headers, content=content, request=request)


class ComposioService:
    def __init__(self, repo: Repository, apps: ProviderApps, registry: Registry, http: httpx.AsyncClient):
        self.repo, self.apps, self.registry, self.http = repo, apps, registry, http

    # ------------------------------------------------------------------ configuración
    def api_key(self) -> str:
        return (self.apps.fields("composio") or {}).get("api_key", "")

    def enabled(self) -> bool:
        return bool(self.api_key())

    def mode(self, provider_id: str | None) -> str:
        if not provider_id:
            return "own"
        return self.repo.get_setting(DEFAULT_TENANT, f"connect_via.{provider_id}") or "own"

    def set_mode(self, provider_id: str, mode: str) -> None:
        self.repo.set_setting(DEFAULT_TENANT, f"connect_via.{provider_id}", "composio" if mode == "composio" else None)

    def supports(self, provider_id: str) -> bool:
        return any(i.composio_toolkit for i in self.registry.integrations_of(provider_id))

    def uses_composio(self, integ: Integration) -> bool:
        if integ.id.startswith("cx_"):  # app del catálogo de Composio: siempre por Composio
            return self.enabled() and integ.auth_type != "none"
        return bool(integ.composio_toolkit) and self.enabled() and self.mode(integ.provider) == "composio"

    # ------------------------------------------------------------------ API
    async def _req(self, method: str, path: str, **kw: Any) -> Any:
        key = self.api_key()
        if not key:
            raise HubError("needs_app_credentials", "Falta la API key de Composio (Configuración → Composio)")
        try:
            resp = await self.http.request(method, f"{API}{path}", headers={"x-api-key": key}, **kw)
        except httpx.HTTPError as exc:
            raise HubError("network_error", f"No se pudo contactar a Composio: {exc}") from exc
        if not resp.is_success:
            raise HubError("composio_error", f"Composio respondió {resp.status_code}", body=resp.text[:800])
        return resp.json() if resp.content else {}

    async def auth_config_id(self, toolkit: str) -> str:
        key = f"composio.auth_config.{toolkit}"
        cached = self.repo.get_setting(DEFAULT_TENANT, key)
        if cached:
            return cached
        found = await self._req("GET", "/auth_configs", params={"toolkit_slug": toolkit, "is_composio_managed": "true",
                                                                 "limit": 50})
        items = [i for i in found.get("items", []) if i.get("status", "ENABLED") == "ENABLED"]
        if items:
            cid = items[0]["id"]
        else:
            created = await self._req("POST", "/auth_configs", json={
                "toolkit": {"slug": toolkit}, "auth_config": {"type": "use_composio_managed_auth"}})
            cid = created["auth_config"]["id"]
        self.repo.set_setting(DEFAULT_TENANT, key, cid)
        return cid

    @staticmethod
    def user_id(tenant_id: str) -> str:
        return f"linkhub-{tenant_id}"

    async def start_link(self, integ: Integration, tenant_id: str, callback_url: str) -> tuple[str, str]:
        auth_config = await self.auth_config_id(integ.composio_toolkit or "")
        res = await self._req("POST", "/connected_accounts/link", json={
            "auth_config_id": auth_config, "user_id": self.user_id(tenant_id), "callback_url": callback_url})
        return res["redirect_url"], res["connected_account_id"]

    async def get_account(self, account_id: str) -> dict[str, Any]:
        return await self._req("GET", f"/connected_accounts/{account_id}")

    async def delete_account(self, account_id: str) -> None:
        try:
            await self._req("DELETE", f"/connected_accounts/{account_id}")
        except HubError as exc:
            log.warning("No se pudo borrar la cuenta %s en Composio: %s", account_id, exc.message)

    def client_for(self, integ: Integration, creds: dict[str, Any]) -> httpx.AsyncClient:
        prov = self.registry.provider_for(integ)
        transport = ComposioTransport(self.http, self.api_key(), creds["connected_account_id"],
                                      prov.composio_domains if prov else [])
        return httpx.AsyncClient(transport=transport, timeout=httpx.Timeout(60.0),
                                 headers={"User-Agent": "LinkHub/2.0"})

    async def verify(self) -> tuple[str, str]:
        prov = self.registry.providers.get("composio")
        if not prov or not prov.verify:
            return "warn", "Sin verificación"
        return await prov.verify(self.http, self.apps.fields("composio") or {})
