"""Flujo OAuth 2.0 genérico: una app por proveedor, una conexión por integración.

La redirect URI es una sola por proveedor (/oauth/callback/<provider>), así que en Google Cloud o Microsoft
Entra se registra una vez y sirve para Gmail, Drive, Calendar, etc. El ``state`` (un solo uso, 10 min)
recuerda qué integración y qué tenant iniciaron el flujo, y el code_verifier si hay PKCE.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
from typing import Any
from urllib.parse import urlencode

import httpx

from ...sdk import Integration, Provider, token_to_credentials
from ..config import Settings
from ..db.repositories import Repository
from ..errors import HubError
from ..registry import Registry
from ..tenancy import current_tenant, use_tenant
from .connections import ConnectionService
from .provider_apps import ProviderApps


log = logging.getLogger("linkhub")


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


class OAuthService:
    def __init__(self, settings: Settings, registry: Registry, repo: Repository, http: httpx.AsyncClient,
                 connections: ConnectionService, apps: ProviderApps):
        self.settings, self.registry, self.repo, self.http = settings, registry, repo, http
        self.apps = apps
        self.connections = connections

    def callback_url(self, provider_id: str) -> str:
        return f"{self.settings.base_url}/oauth/callback/{provider_id}"

    def _provider(self, integ: Integration) -> Provider:
        prov = self.registry.provider_for(integ)
        if integ.auth_type != "oauth2" or not prov:
            raise HubError("not_oauth", f"{integ.name} se conecta desde el panel: "
                                        f"{self.settings.base_url}/integrations/{integ.id}")
        return prov

    def start_url(self, integ: Integration) -> str:
        prov = self._provider(integ)
        tenant = current_tenant()
        app = self.apps.get(prov.id)
        if not app:
            raise HubError(
                "needs_app_credentials",
                f"Falta configurar la app OAuth de {prov.name} en LinkHub (Configuración → {prov.name})",
                provider=prov.id,
                panel_url=f"{self.settings.base_url}/settings/providers/{prov.id}",
                redirect_uri=self.callback_url(prov.id),
            )
        verifier, challenge = _pkce_pair() if prov.pkce else (None, None)
        state = self.repo.new_oauth_state(tenant, integ.id, verifier)
        scopes = self.registry.scopes_for(integ)
        params = {
            "response_type": "code",
            "client_id": app[0],
            **({"redirect_uri": self.callback_url(prov.id)} if prov.send_redirect_uri else {}),
            **({"scope": prov.scope_separator.join(scopes)} if scopes else {}),
            "state": state,
            **prov.extra_authorize_params,
            **integ.extra_authorize_params,
        }
        if challenge:
            params.update(code_challenge=challenge, code_challenge_method="S256")
        return f"{prov.authorize_url}?{urlencode(params)}"

    # ------------------------------------------------------------------ diagnóstico
    def record_event(self, key: str, kind: str, message: str, tenant_id: str | None = None) -> None:
        """Guarda el último intento de conexión de una integración (o de un proveedor, si no se sabe cuál)."""
        (log.info if kind == "connected" else log.warning)("OAuth %s %s: %s", key, kind, message)
        self.repo.set_event(tenant_id or current_tenant(), key, kind, message)

    def scope_hint(self, integ: Integration | None) -> str:
        if not integ:
            return ""
        return (f". La app no tiene habilitados todos los permisos que pide LinkHub "
                f"({', '.join(self.registry.scopes_for(integ))}). {integ.setup_notes}").rstrip()

    async def callback(self, provider_id: str, code: str, state: str) -> dict[str, Any]:
        saved = self.repo.peek_oauth_state(state) if state else None
        key = (saved or {}).get("integration") or provider_id
        try:
            res = await self._callback(provider_id, code, state)
        except HubError as exc:
            detail = json.dumps(exc.details, ensure_ascii=False, default=str)[:1500]
            self.record_event(key, exc.code, f"{exc.message} {detail}".strip(),
                              tenant_id=(saved or {}).get("tenant_id"))
            raise
        self.record_event(res["integration_id"], "connected", f"Conectado: {res['account_label']}",
                          tenant_id=res["tenant_id"])
        return res

    async def _callback(self, provider_id: str, code: str, state: str) -> dict[str, Any]:
        saved = self.repo.pop_oauth_state(state)
        if not saved:
            raise HubError("invalid_state", "El enlace de autorización venció, ya se usó o no es válido; empezá de "
                                            "nuevo desde 'Conectar' en el panel")
        integ = self.registry.get(saved["integration"])
        if not integ or integ.provider != provider_id:
            raise HubError("invalid_state", "La autorización no corresponde a este proveedor; empezá de nuevo")
        prov = self._provider(integ)
        with use_tenant(saved["tenant_id"]):
            app = self.apps.get(prov.id)
            if not app:
                raise HubError("needs_app_credentials", f"La app OAuth de {prov.name} no está configurada")
            client_id, client_secret = app
            resp = await prov.exchange_code(self.http, code=code, redirect_uri=self.callback_url(prov.id),
                                            client_id=client_id, client_secret=client_secret,
                                            code_verifier=saved["code_verifier"])
            if not resp.is_success:
                raise HubError("token_exchange_failed", f"{prov.name} rechazó el código ({resp.status_code})",
                               body=resp.text[:1000])
            token = resp.json()
            finalize = integ.finalize or prov.finalize
            creds = (await finalize(self.http, token, client_id, client_secret) if finalize
                     else token_to_credentials(token))
            result = await self.connections.save_new_connection(integ, creds)
        return {**result, "tenant_id": saved["tenant_id"]}
