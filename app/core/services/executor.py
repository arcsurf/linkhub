"""Ejecución de acciones: validación, confirmación, idempotencia, renovación de token y registro."""

from __future__ import annotations

import json
import logging
import time
from typing import Any

import httpx

from ...sdk import ActionContext, ActionError, AuthExpired
from ..db.repositories import Repository
from ..errors import HubError
from ..tenancy import current_tenant
from .catalog import CatalogService
from .connections import ConnectionService

log = logging.getLogger("linkhub")
MAX_INLINE_RESULT_CHARS = 20_000


class Executor:
    def __init__(self, repo: Repository, catalog: CatalogService, connections: ConnectionService):
        self.repo, self.catalog, self.connections = repo, catalog, connections
        self.composio_catalog: Any = None  # ComposioCatalog (lo asigna Hub)

    async def execute(self, integration_id: str, action_id: str, payload: dict[str, Any] | None,
                      connection_id: int | str | None = None, idempotency_key: str | None = None,
                      confirm: bool = False) -> dict[str, Any]:
        if self.composio_catalog is not None and self.composio_catalog.is_dynamic(integration_id):
            if self.catalog.registry.get(integration_id) is None:
                await self.composio_catalog.refresh(force=True)
            await self.composio_catalog.ensure_actions(self.catalog.integration(integration_id))
        integ = self.catalog.integration(integration_id)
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
        tenant = current_tenant()
        idem = idempotency_key if action.side_effect != "read" else None
        if idem:
            prev = self.repo.find_execution_by_idempotency(tenant, integ.id, action.id, idem)
            if prev and prev["status"] == "succeeded":
                return {**prev, "replayed": True}
        app_cfg = self.connections.apps.fields(integ.provider) if integ.provider else None
        if integ.auth_type == "none":
            # Datos públicos: no hay cuenta ni credenciales del usuario.
            conn: dict[str, Any] | None = None
            creds: dict[str, Any] = {}
        elif integ.auth_type == "app":
            # Credenciales de la plataforma (token de bot, API key) cargadas en Configuración.
            if not app_cfg:
                raise HubError("needs_app_credentials", f"Falta configurar {integ.name} en Configuración",
                               panel_url=f"{self.connections.settings.base_url}/settings/providers/{integ.provider}")
            conn, creds = None, dict(app_cfg)
        else:
            cid = int(connection_id) if connection_id not in (None, "") else None
            conn = self.repo.get_connection(tenant, integ.id, cid)
            if not conn:
                raise HubError("not_connected", f"{integ.name} no está conectado",
                               connect_url=self.connections.connect_url(integ))
            creds = await self.connections.fresh_credentials(integ, conn)
        conn_id = conn["id"] if conn else None

        client = self.connections.http_for(integ, creds)  # antes de registrar: puede faltar la config de Composio
        exec_id = self.repo.start_execution(tenant, integ.id, action.id, conn_id, payload, idem)
        started = time.time()
        ctx = ActionContext(client, creds,
                            (lambda c: self.repo.update_credentials(tenant, conn_id, c)) if conn else (lambda c: None),
                            app=dict(app_cfg or {}))
        log_extra = {"integration": integ.id, "action": action.id, "execution_id": exec_id}
        try:
            output = await action.handler(ctx, payload)
        except HubError as exc:
            self.repo.finish_execution(exec_id, "failed", error=exc.message)
            raise
        except AuthExpired as exc:
            if conn:
                self.repo.set_health(tenant, conn_id, "needs_reauth", str(exc))
            self.repo.finish_execution(exec_id, "failed", error=str(exc))
            log.warning("Ejecución fallida: token vencido", extra=log_extra)
            raise HubError("needs_reauth", str(exc), execution_id=exec_id, details=exc.details,
                           connect_url=self.connections.connect_url(integ)) from exc
        except ActionError as exc:
            self.repo.finish_execution(exec_id, "failed", error=str(exc))
            log.info("Ejecución fallida: %s", exc, extra=log_extra)
            raise HubError("action_failed", str(exc), execution_id=exec_id, status=exc.status,
                           details=exc.details, retryable=exc.retryable) from exc
        except httpx.HTTPError as exc:
            self.repo.finish_execution(exec_id, "failed", error=repr(exc))
            log.warning("Ejecución fallida: error de red", extra=log_extra)
            raise HubError("network_error", f"Error de red hablando con {integ.name}: {exc}",
                           execution_id=exec_id, retryable=True) from exc
        finally:
            if client is not self.connections.http:
                await client.aclose()
        self.repo.finish_execution(exec_id, "succeeded", output=output)
        log.info("Ejecución OK", extra=log_extra)
        if conn and conn["status"] != "healthy":
            self.repo.set_health(tenant, conn_id, "healthy")
        result: dict[str, Any] = {
            "execution_id": exec_id, "status": "succeeded", "integration_id": integ.id, "action_id": action.id,
            "connection_id": conn_id, "started_at": started, "finished_at": time.time(),
        }
        dumped = json.dumps(output, ensure_ascii=False, default=str)
        if len(dumped) > MAX_INLINE_RESULT_CHARS:
            result.update(result_stored=True, size_chars=len(dumped), preview=dumped[:2000],
                          hint="Usá get_execution con offset/limit para leer el resto")
        else:
            result["output"] = output
        return result

    def get_execution(self, execution_id: str, offset: int = 0, limit: int = MAX_INLINE_RESULT_CHARS) -> dict[str, Any]:
        ex = self.repo.get_execution(current_tenant(), execution_id)
        if not ex:
            raise HubError("unknown_execution", f"No existe la ejecución {execution_id}")
        dumped = json.dumps(ex.get("output"), ensure_ascii=False, default=str)
        if len(dumped) > limit or offset:
            ex["output"] = None
            ex["output_slice"] = dumped[offset: offset + limit]
            ex["size_chars"] = len(dumped)
            ex["next_offset"] = offset + limit if offset + limit < len(dumped) else None
        return ex
