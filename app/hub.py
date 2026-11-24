"""Lógica central: catálogo, conexiones, flujo OAuth y ejecución de acciones.

Lo usan tanto el servidor MCP como el panel web.
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any
from urllib.parse import urlencode

import httpx

from .config import Settings
from .integrations import REGISTRY, get_integration
from .integrations.base import ActionContext, ActionError, AuthExpired, Integration
from .store import Store

log = logging.getLogger("linkhub")

MAX_INLINE_RESULT_CHARS = 20_000


class HubError(Exception):
    def __init__(self, code: str, message: str, **details: Any):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details

    def as_dict(self) -> dict[str, Any]:
        return {"status": "failed", "error": {"code": self.code, "message": self.message, **self.details}}


class Hub:
    def __init__(self, settings: Settings, store: Store, http: httpx.AsyncClient | None = None):
        self.settings = settings
        self.store = store
        self.http = http or httpx.AsyncClient(timeout=httpx.Timeout(30.0), headers={"User-Agent": "LinkHub/1.0"})

    # ------------------------------------------------------------------ catálogo
    def _integration(self, integration_id: str) -> Integration:
        integ = get_integration(integration_id)
        if not integ:
            raise HubError("unknown_integration", f"No existe la integración '{integration_id}'",
                           available=sorted(REGISTRY))
        return integ

    def callback_url(self, integration_id: str) -> str:
        return f"{self.settings.base_url}/oauth/callback/{integration_id}"

    def connection_state(self, integ: Integration) -> dict[str, Any]:
        conns = self.store.list_connections(integ.id)
        default = conns[0] if conns else None
        app_ready = integ.auth_type != "oauth2" or self.store.get_oauth_app(integ.id) is not None
        return {
            "integration_id": integ.id,
            "connected": bool(default),
            "state": (default["status"] if default else ("not_connected" if app_ready else "needs_app_credentials")),
            "account_label": default["label"] if default else None,
            "can_execute": bool(default and default["status"] == "healthy"),
            "needs_reauth": bool(default and default["status"] == "needs_reauth"),
            "health_reason": default["health_reason"] if default else None,
            "last_oauth_event": self._event(integ.id),
            "connections": [{"id": c["id"], "label": c["label"], "is_default": c["is_default"], "status": c["status"],
                             **self._expiry(integ.id, c["id"])}
                            for c in conns],
        }

    def _expiry(self, integration_id: str, connection_id: int) -> dict[str, Any]:
        """Vencimiento del token (sin exponer el token). None si la integración no informa vencimiento."""
        conn = self.store.get_connection(integration_id, connection_id)
        exp = (conn or {}).get("credentials", {}).get("expires_at")
        if not exp:
            return {"token_expires_at": None, "token_days_left": None}
        return {"token_expires_at": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(exp)),
                "token_days_left": round((exp - time.time()) / 86400, 1),
                "auto_refresh": bool(self._integration(integration_id).refresh)}

    def _event(self, integration_id: str) -> dict[str, Any] | None:
        ev = self.store.get_event(integration_id)
        if ev:
            ev["at_utc"] = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ev["at"]))
        return ev

    def record_oauth_event(self, integration_id: str, kind: str, message: str) -> None:
        (log.warning if kind != "connected" else log.info)("OAuth %s %s: %s", integration_id, kind, message)
        self.store.set_event(integration_id, kind, message)

    def list_integrations(self, connected_only: bool = False) -> dict[str, Any]:
        items = []
        for integ in REGISTRY.values():
            st = self.connection_state(integ)
            if connected_only and not st["connected"]:
                continue
            items.append({**integ.summary(), "connected": st["connected"], "connection_state": st["state"],
                          "account_label": st["account_label"]})
        return {"items": items, "total": len(items)}

    def get_integration_info(self, integration_id: str) -> dict[str, Any]:
        integ = self._integration(integration_id)
        return {
            **integ.summary(),
            **{k: v for k, v in self.connection_state(integ).items() if k != "integration_id"},
            "setup_notes": integ.setup_notes,
            "actions": [a.summary() for a in integ.actions.values()],
        }

    def list_actions(self, integration_id: str) -> dict[str, Any]:
        integ = self._integration(integration_id)
        return {"integration_id": integ.id, "items": [a.full(integ.id) for a in integ.actions.values()],
                "total": len(integ.actions)}

    def get_action(self, integration_id: str, action_id: str) -> dict[str, Any]:
        integ = self._integration(integration_id)
        action = integ.actions.get(action_id)
        if not action:
            raise HubError("unknown_action", f"'{integration_id}' no tiene la acción '{action_id}'",
                           available=sorted(integ.actions))
        return action.full(integ.id)

    def search(self, query: str) -> dict[str, Any]:
        words = [w for w in (query or "").lower().split() if w]
        hits = []
        for integ in REGISTRY.values():
            for a in integ.actions.values():
                text = f"{integ.id} {integ.name} {a.id} {a.description}".lower()
                score = sum(w in text for w in words)
                if score:
                    hits.append((score, {"kind": "action", "integration_id": integ.id, **a.summary(),
                                         "connected": self.connection_state(integ)["connected"]}))
        hits.sort(key=lambda x: -x[0])
        return {"items": [h for _, h in hits[:20]]}

    # ------------------------------------------------------------------ OAuth
    def oauth_start_url(self, integration_id: str) -> str:
        integ = self._integration(integration_id)
        if integ.auth_type != "oauth2" or not integ.oauth:
            raise HubError("not_oauth", f"{integ.name} se conecta con API key desde el panel: {self.settings.base_url}/")
        app = self.store.get_oauth_app(integ.id)
        if not app:
            raise HubError(
                "needs_app_credentials",
                f"Primero cargá el client_id y client_secret de tu app de {integ.name} en el panel",
                panel_url=f"{self.settings.base_url}/integrations/{integ.id}",
                developer_portal=integ.oauth.developer_portal,
                redirect_uri=self.callback_url(integ.id),
            )
        client_id, _ = app
        state = self.store.new_oauth_state(integ.id)
        params = {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": self.callback_url(integ.id),
            "scope": integ.oauth.scope_separator.join(integ.oauth.scopes),
            "state": state,
            **integ.oauth.extra_authorize_params,
        }
        return f"{integ.oauth.authorize_url}?{urlencode(params)}"

    def connect_app(self, integration_id: str) -> dict[str, Any]:
        integ = self._integration(integration_id)
        if integ.auth_type == "api_key":
            return {"integration_id": integ.id, "status": "pending_user_action",
                    "connect_url": f"{self.settings.base_url}/integrations/{integ.id}",
                    "instructions": f"Abrí el link y cargá la API key de {integ.name} en el panel de LinkHub."}
        return {"integration_id": integ.id, "status": "pending_user_action",
                "connect_url": f"{self.settings.base_url}/connect/{integ.id}",
                "instructions": "Abrí el link en el navegador (sesión iniciada en el panel) y autorizá el acceso."}

    async def oauth_callback(self, integration_id: str, code: str, state: str) -> dict[str, Any]:
        try:
            res = await self._oauth_callback(integration_id, code, state)
        except HubError as exc:
            self.record_oauth_event(integration_id, exc.code, f"{exc.message} {json.dumps(exc.details, ensure_ascii=False, default=str)[:1500]}")
            raise
        self.record_oauth_event(integration_id, "connected", f"Conectado: {res['account_label']}")
        return res

    async def _oauth_callback(self, integration_id: str, code: str, state: str) -> dict[str, Any]:
        integ = self._integration(integration_id)
        saved = self.store.pop_oauth_state(state)
        if not saved or saved["integration"] != integ.id:
            raise HubError("invalid_state", "El enlace de autorización venció, ya se usó o no es válido; empezá de nuevo "
                           "desde 'Conectar cuenta' en el panel")
        app = self.store.get_oauth_app(integ.id)
        if not app or not integ.oauth:
            raise HubError("needs_app_credentials", "Faltan las credenciales de la app")
        client_id, client_secret = app
        resp = await self.http.post(
            integ.oauth.token_url,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.callback_url(integ.id),
                "client_id": client_id,
                "client_secret": client_secret,
            },
            headers={"Accept": "application/json"},
        )
        if not resp.is_success:
            raise HubError("token_exchange_failed", f"{integ.name} rechazó el código ({resp.status_code})",
                           body=resp.text[:1000])
        token = resp.json()
        creds = await integ.oauth.finalize(self.http, token, client_id, client_secret) if integ.oauth.finalize else token
        return await self._save_new_connection(integ, creds)

    async def add_api_key_connection(self, integration_id: str, values: dict[str, str]) -> dict[str, Any]:
        integ = self._integration(integration_id)
        missing = [f.name for f in integ.api_key_fields if not values.get(f.name)]
        if missing:
            raise HubError("missing_fields", "Faltan campos", fields=missing)
        return await self._save_new_connection(integ, {f.name: values[f.name].strip() for f in integ.api_key_fields})

    async def _save_new_connection(self, integ: Integration, creds: dict[str, Any]) -> dict[str, Any]:
        label = None
        if integ.describe_account:
            holder = {"creds": creds}
            ctx = ActionContext(self.http, creds, lambda c: holder.update(creds=c))
            try:
                label = await integ.describe_account(ctx)
            except ActionError as exc:
                raise HubError("credentials_rejected", f"{integ.name} rechazó las credenciales: {exc}",
                               details=exc.details) from exc
            creds = holder["creds"]
        conn_id = self.store.add_connection(integ.id, creds, label)
        log.info("Nueva conexión %s #%s (%s)", integ.id, conn_id, label)
        return {"integration_id": integ.id, "connection_id": conn_id, "account_label": label}

    # ------------------------------------------------------------------ ejecución
    async def _maybe_refresh(self, integ: Integration, conn: dict[str, Any]) -> dict[str, Any]:
        creds = conn["credentials"]
        exp = creds.get("expires_at")
        if exp and exp < time.time():
            if not integ.refresh:
                self.store.set_health(conn["id"], "needs_reauth", "El token venció")
                raise HubError("needs_reauth", f"El token de {integ.name} venció; reconectá la cuenta",
                               connect_url=f"{self.settings.base_url}/connect/{integ.id}")
        if integ.refresh and exp and exp - time.time() < integ.refresh_before_seconds:
            app = self.store.get_oauth_app(integ.id) or ("", "")
            try:
                creds = await integ.refresh(self.http, creds, *app)
                self.store.update_credentials(conn["id"], creds)
                log.info("Token de %s #%s renovado", integ.id, conn["id"])
            except ActionError as exc:
                log.warning("No se pudo renovar el token de %s: %s", integ.id, exc)
        return creds

    async def execute(self, integration_id: str, action_id: str, payload: dict[str, Any] | None,
                      connection_id: int | str | None = None, idempotency_key: str | None = None,
                      confirm: bool = False) -> dict[str, Any]:
        integ = self._integration(integration_id)
        action = integ.actions.get(action_id)
        if not action:
            raise HubError("unknown_action", f"'{integration_id}' no tiene la acción '{action_id}'",
                           available=sorted(integ.actions))
        payload = payload or {}
        missing = [k for k in action.input_schema.get("required", []) if k not in payload]
        if missing:
            raise HubError("invalid_input", "Faltan campos obligatorios", missing=missing,
                           input_schema=action.input_schema)
        if action.requires_confirmation and not confirm:
            raise HubError("confirmation_required",
                           f"'{action_id}' es una acción de tipo {action.side_effect}: confirmá con el usuario y "
                           "reintentá con confirm=true", side_effect_level=action.side_effect)
        if idempotency_key:
            prev = self.store.find_execution_by_idempotency(integ.id, action.id, idempotency_key)
            if prev and prev["status"] == "succeeded":
                return {**prev, "replayed": True}
        conn = self.store.get_connection(integ.id, int(connection_id) if connection_id not in (None, "") else None)
        if not conn:
            raise HubError("not_connected", f"{integ.name} no está conectado",
                           connect_url=self.connect_app(integ.id)["connect_url"])
        creds = await self._maybe_refresh(integ, conn)

        exec_id = self.store.start_execution(integ.id, action.id, conn["id"], payload,
                                             idempotency_key if action.side_effect != "read" else None)
        started = time.time()
        ctx = ActionContext(self.http, creds, lambda c: self.store.update_credentials(conn["id"], c))
        try:
            output = await action.handler(ctx, payload)
        except AuthExpired as exc:
            self.store.set_health(conn["id"], "needs_reauth", str(exc))
            self.store.finish_execution(exec_id, "failed", error=str(exc))
            raise HubError("needs_reauth", str(exc), execution_id=exec_id, details=exc.details,
                           connect_url=f"{self.settings.base_url}/connect/{integ.id}") from exc
        except ActionError as exc:
            self.store.finish_execution(exec_id, "failed", error=str(exc))
            raise HubError("action_failed", str(exc), execution_id=exec_id, status=exc.status,
                           details=exc.details, retryable=exc.retryable) from exc
        except httpx.HTTPError as exc:
            self.store.finish_execution(exec_id, "failed", error=repr(exc))
            raise HubError("network_error", f"Error de red hablando con {integ.name}: {exc}",
                           execution_id=exec_id, retryable=True) from exc
        self.store.finish_execution(exec_id, "succeeded", output=output)
        if conn["status"] != "healthy":
            self.store.set_health(conn["id"], "healthy")
        result: dict[str, Any] = {
            "execution_id": exec_id, "status": "succeeded", "integration_id": integ.id, "action_id": action.id,
            "connection_id": conn["id"], "started_at": started, "finished_at": time.time(),
        }
        dumped = json.dumps(output, ensure_ascii=False, default=str)
        if len(dumped) > MAX_INLINE_RESULT_CHARS:
            result.update(result_stored=True, size_chars=len(dumped),
                          preview=dumped[:2000], hint="Usá get_execution con offset/limit para leer el resto")
        else:
            result["output"] = output
        return result

    def get_execution(self, execution_id: str, offset: int = 0, limit: int = MAX_INLINE_RESULT_CHARS) -> dict[str, Any]:
        ex = self.store.get_execution(execution_id)
        if not ex:
            raise HubError("unknown_execution", f"No existe la ejecución {execution_id}")
        dumped = json.dumps(ex.get("output"), ensure_ascii=False, default=str)
        if len(dumped) > limit or offset:
            ex["output"] = None
            ex["output_slice"] = dumped[offset: offset + limit]
            ex["size_chars"] = len(dumped)
            ex["next_offset"] = offset + limit if offset + limit < len(dumped) else None
        return ex

