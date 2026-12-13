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
from ..tenancy import DEFAULT_TENANT, current_tenant, use_tenant
from .connections import ConnectionService
from .provider_apps import ProviderApps


log = logging.getLogger("linkhub")
TEST_PREFIX = "__test__:"   # state de "Probar con inicio de sesión": no crea ninguna conexión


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

    def _authorize_url(self, prov: Provider, client_id: str, state: str, scopes: list[str],
                       challenge: str | None, extra: dict[str, str] | None = None) -> str:
        redirect = self.callback_url(prov.id)
        params: dict[str, str] = {}
        if prov.kind == "token_fragment":
            # El token vuelve en el fragmento (#token=…): el state viaja en la query de la URL de retorno.
            params[prov.redirect_param] = f"{redirect}?state={state}"
        else:
            params["response_type"] = "code"
            params["state"] = state
            if prov.send_redirect_uri:
                params[prov.redirect_param] = redirect
        params[prov.client_id_param] = client_id
        if scopes:
            params[prov.scope_param] = prov.scope_separator.join(scopes)
        params.update(prov.extra_authorize_params)
        params.update(extra or {})
        if challenge:
            params.update(code_challenge=challenge, code_challenge_method="S256")
        return f"{prov.authorize_url}?{urlencode(params)}"

    def start_url(self, integ: Integration, return_to: str | None = None) -> str:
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
        state = self.repo.new_oauth_state(tenant, integ.id, verifier, return_to=return_to)
        return self._authorize_url(prov, app[0], state, self.registry.scopes_for(integ), challenge,
                                   integ.extra_authorize_params)

    # ------------------------------------------------------------------ prueba de la app OAuth
    @staticmethod
    def test_key(provider_id: str) -> str:
        return f"test:{provider_id}"

    def _test_provider(self, provider_id: str):
        prov = self.registry.providers.get(provider_id)
        if not prov:
            raise HubError("unknown_provider", f"No existe el proveedor '{provider_id}'")
        return prov

    def start_test_url(self, provider_id: str) -> str:
        """Pantalla de autorización con permisos mínimos; al volver se valida el canje y se descarta el token."""
        prov = self._test_provider(provider_id)
        app = self.apps.get(prov.id)
        if not app:
            raise HubError("needs_app_credentials", f"Primero guardá el Client ID y el secret de {prov.name}")
        if prov.kind == "app_key":
            raise HubError("not_oauth", f"{prov.name} no tiene inicio de sesión: usá 'Probar credenciales'")
        verifier, challenge = _pkce_pair() if prov.pkce else (None, None)
        state = self.repo.new_oauth_state(current_tenant(), TEST_PREFIX + prov.id, verifier)
        scopes = prov.test_scopes if prov.test_scopes is not None else prov.base_scopes
        return self._authorize_url(prov, app[0], state, scopes, challenge)

    def record_test(self, provider_id: str, result: dict[str, Any], tenant_id: str | None = None) -> None:
        self.record_event(self.test_key(provider_id), f"test_{result['status']}",
                          json.dumps(result, ensure_ascii=False), tenant_id=tenant_id)

    def last_test(self, provider_id: str) -> dict[str, Any] | None:
        ev = self.repo.get_event(DEFAULT_TENANT, self.test_key(provider_id))
        if not ev:
            return None
        try:
            return json.loads(ev["message"])
        except ValueError:
            return None

    async def run_check(self, provider_id: str) -> dict[str, Any]:
        from .provider_check import run_checks
        prov = self._test_provider(provider_id)
        result = await run_checks(self.http, prov, self.apps.get(prov.id), self.callback_url(prov.id),
                                  self.apps.fields(prov.id))
        self.record_test(prov.id, result, tenant_id=DEFAULT_TENANT)
        return result

    def login_test_result(self, provider_id: str, status: str, detail: str) -> dict[str, Any]:
        import time as _time
        return {"kind": "login", "status": status, "at": _time.time(),
                "checks": [{"name": "Inicio de sesión y canje del código", "status": status, "detail": detail}]}

    async def _test_callback(self, provider_id: str, code: str, saved: dict[str, Any]) -> dict[str, Any]:
        prov = self._test_provider(saved["integration"][len(TEST_PREFIX):])
        if prov.id != provider_id:
            raise HubError("invalid_state", "La prueba no corresponde a este proveedor")
        app = self.apps.get(prov.id)
        if not app:
            raise HubError("needs_app_credentials", f"La app OAuth de {prov.name} no está configurada")
        resp = await prov.exchange_code(self.http, code=code, redirect_uri=self.callback_url(prov.id),
                                        client_id=app[0], client_secret=app[1], code_verifier=saved["code_verifier"])
        try:
            token = resp.json()
        except ValueError:
            token = {}
        if resp.is_success and isinstance(token, dict) and token.get("access_token"):
            # El token se descarta: la prueba no crea ninguna conexión.
            result = self.login_test_result(prov.id, "ok", f"{prov.name} autorizó y entregó un token: la app, el secret "
                                                           "y la redirect URI funcionan. El token se descartó.")
        else:
            result = self.login_test_result(prov.id, "fail", f"{prov.name} autorizó pero rechazó el canje del código "
                                                             f"({resp.status_code}): {resp.text[:400]}")
        self.record_test(prov.id, result, tenant_id=saved["tenant_id"])
        return {"test": True, "provider_id": prov.id, "status": result["status"],
                "detail": result["checks"][0]["detail"]}

    # ------------------------------------------------------------------ Composio (apps OAuth gestionadas)
    def composio_callback_url(self, state: str) -> str:
        return f"{self.settings.base_url}/oauth/composio/callback?state={state}"

    async def start_composio(self, integ: Integration, return_to: str | None = None) -> str:
        """Link de conexión de Composio: el usuario inicia sesión con la app OAuth gestionada por Composio."""
        composio = self.connections.composio
        tenant = current_tenant()
        state = self.repo.new_oauth_state(tenant, integ.id, None, return_to=return_to)
        redirect, _account = await composio.start_link(integ, tenant, self.composio_callback_url(state))
        return redirect

    async def composio_callback(self, state: str, status: str, account_id: str) -> dict[str, Any]:
        composio = self.connections.composio
        saved = self.repo.pop_oauth_state(state) if state else None
        if not saved:
            raise HubError("invalid_state", "El enlace de conexión venció o ya se usó; empezá de nuevo")
        integ = self.registry.get(saved["integration"])
        if not integ or not integ.composio_toolkit:
            raise HubError("invalid_state", "La conexión no corresponde a una app con Composio")
        tenant = saved["tenant_id"]
        with use_tenant(tenant):
            try:
                if status and status.lower() != "success":
                    raise HubError("provider_error", f"Composio informó que la conexión falló ({status})")
                if not account_id:
                    raise HubError("invalid_state", "Composio no devolvió la cuenta conectada")
                acc = await composio.get_account(account_id)
                toolkit = str((acc.get("toolkit") or {}).get("slug") or "").lower()
                owner = acc.get("user_id")
                if toolkit != integ.composio_toolkit.lower() or (owner and owner != composio.user_id(tenant)):
                    raise HubError("invalid_state", "La cuenta de Composio no corresponde a esta conexión")
                if str(acc.get("status", "")).upper() != "ACTIVE":
                    raise HubError("provider_error", f"La cuenta de Composio quedó en estado {acc.get('status')}")
                creds = {"via": "composio", "connected_account_id": account_id, "access_token": "composio",
                         "expires_at": None}
                res = await self.connections.save_new_connection(integ, creds)
            except HubError as exc:
                self.record_event(integ.id, exc.code, exc.message, tenant_id=tenant)
                raise
        self.record_event(integ.id, "connected", f"Conectado por Composio: {res['account_label']}", tenant_id=tenant)
        return {**res, "tenant_id": tenant}

    # ------------------------------------------------------------------ flujo con token en el fragmento (Trello)
    async def fragment_callback(self, provider_id: str, state: str, token: str) -> dict[str, Any]:
        saved = self.repo.pop_oauth_state(state) if state else None
        if not saved:
            raise HubError("invalid_state", "El enlace de autorización venció o ya se usó; empezá de nuevo")
        token = (token or "").strip()
        if saved["integration"].startswith(TEST_PREFIX):
            prov = self._test_provider(saved["integration"][len(TEST_PREFIX):])
            ok = bool(token) and prov.id == provider_id
            result = self.login_test_result(prov.id, "ok" if ok else "fail",
                                            f"{prov.name} autorizó y entregó un token: la app funciona. El token se "
                                            "descartó." if ok else f"{prov.name} no devolvió un token")
            self.record_test(prov.id, result, tenant_id=saved["tenant_id"])
            return {"test": True, "provider_id": prov.id, "status": result["status"],
                    "detail": result["checks"][0]["detail"]}
        integ = self.registry.get(saved["integration"])
        if not integ or integ.provider != provider_id or not token:
            raise HubError("invalid_state", "La autorización no corresponde a este proveedor o no trajo token")
        with use_tenant(saved["tenant_id"]):
            try:
                res = await self.connections.save_new_connection(integ, {"access_token": token, "expires_at": None})
            except HubError as exc:
                self.record_event(integ.id, exc.code, exc.message, tenant_id=saved["tenant_id"])
                raise
        self.record_event(integ.id, "connected", f"Conectado: {res['account_label']}", tenant_id=saved["tenant_id"])
        return {**res, "tenant_id": saved["tenant_id"]}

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
        if saved and saved["integration"].startswith(TEST_PREFIX):
            full = self.repo.pop_oauth_state(state)
            if not full:
                raise HubError("invalid_state", "El enlace de prueba venció o ya se usó; probá de nuevo")
            return await self._test_callback(provider_id, code, full)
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
