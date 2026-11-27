"""Conexiones: alta (OAuth o API key), validación de credenciales y renovación de tokens."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from ...sdk import ActionContext, ActionError, AuthExpired, Integration
from ..config import Settings
from ..db.repositories import Repository
from ..errors import HubError
from ..registry import Registry
from ..tenancy import current_tenant
from .provider_apps import ProviderApps

log = logging.getLogger("linkhub")


class ConnectionService:
    def __init__(self, settings: Settings, registry: Registry, repo: Repository, http: httpx.AsyncClient,
                 apps: ProviderApps):
        self.settings, self.registry, self.repo, self.http = settings, registry, repo, http
        self.apps = apps
        self.composio: Any = None  # ComposioService (lo asigna Hub)

    def http_for(self, integ: Integration, creds: dict[str, Any]) -> httpx.AsyncClient:
        """Cliente HTTP para una conexión: el normal, o uno que pasa por el proxy de Composio."""
        if creds.get("via") == "composio":
            if self.composio is None or not self.composio.enabled():
                raise HubError("needs_app_credentials", f"{integ.name} está conectada por Composio pero falta su "
                                                        "API key (Configuración → Composio)")
            return self.composio.client_for(integ, creds)
        return self.http

    def connect_url(self, integ: Integration) -> str:
        return f"{self.settings.base_url}/connect/{integ.id}"

    async def add_api_key_connection(self, integ: Integration, values: dict[str, str]) -> dict[str, Any]:
        if integ.auth_type != "api_key":
            raise HubError("not_api_key", f"{integ.name} no se conecta con API key")
        missing = [f.label for f in integ.api_key_fields if f.required and not (values.get(f.name) or "").strip()]
        if missing:
            raise HubError("missing_fields", f"Faltan campos: {', '.join(missing)}", fields=missing)
        creds = {f.name: (values.get(f.name) or "").strip() for f in integ.api_key_fields
                 if (values.get(f.name) or "").strip()}
        return await self.save_new_connection(integ, creds)

    async def save_new_connection(self, integ: Integration, creds: dict[str, Any]) -> dict[str, Any]:
        label = None
        if integ.describe_account:
            holder = {"creds": creds}
            app_cfg = self.apps.fields(integ.provider) if integ.provider else None
            client = self.http_for(integ, creds)
            ctx = ActionContext(client, creds, lambda c: holder.update(creds=c), app=dict(app_cfg or {}))
            try:
                label = await integ.describe_account(ctx)
            except ActionError as exc:
                raise HubError("credentials_rejected", f"{integ.name} rechazó las credenciales: {exc}",
                               details=exc.details) from exc
            except httpx.HTTPError as exc:
                raise HubError("network_error", f"No se pudo contactar a {integ.name}: {exc}") from exc
            finally:
                if client is not self.http:
                    await client.aclose()
            creds = holder["creds"]
        conn_id = self.repo.add_connection(current_tenant(), integ.id, creds, label)
        log.info("Nueva conexión", extra={"integration": integ.id, "connection_id": conn_id})
        return {"integration_id": integ.id, "connection_id": conn_id, "account_label": label}

    async def fresh_credentials(self, integ: Integration, conn: dict[str, Any]) -> dict[str, Any]:
        """Devuelve credenciales vigentes, renovando el token si está por vencer."""
        creds = conn["credentials"]
        exp = creds.get("expires_at")
        if integ.auth_type != "oauth2" or not exp:
            return creds
        prov = self.registry.provider_for(integ)
        refresh = integ.refresh or (prov.refresh if prov else None)
        if not refresh and prov and creds.get("refresh_token"):
            refresh = prov.default_refresh
        before = integ.refresh_before_seconds or (prov.refresh_before_seconds if prov else 300)
        now = time.time()
        tenant = current_tenant()
        if exp < now and not refresh:
            self.repo.set_health(tenant, conn["id"], "needs_reauth", "El token venció")
            raise HubError("needs_reauth", f"El token de {integ.name} venció; reconectá la cuenta",
                           connect_url=self.connect_url(integ))
        if refresh and exp - now < before:
            app = self.apps.get(integ.provider or "") or ("", "")
            try:
                creds = await refresh(self.http, creds, *app)
                self.repo.update_credentials(tenant, conn["id"], creds)
                log.info("Token renovado", extra={"integration": integ.id, "connection_id": conn["id"]})
            except AuthExpired as exc:
                if exp < now:
                    self.repo.set_health(tenant, conn["id"], "needs_reauth", str(exc))
                    raise HubError("needs_reauth", str(exc), connect_url=self.connect_url(integ)) from exc
                log.warning("No se pudo renovar el token de %s: %s", integ.id, exc)
            except (ActionError, httpx.HTTPError) as exc:
                log.warning("No se pudo renovar el token de %s: %s", integ.id, exc)
        return creds
