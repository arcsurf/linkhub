"""Fachada del núcleo: la usan el servidor MCP y el panel web.

Arma los servicios (catálogo, conexiones, OAuth, ejecución) sobre un Repository y un Registry. No guarda
estado propio: todo vive en la base, así que se pueden correr varias réplicas detrás de un balanceador.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

from ..sdk import Integration
from .config import Settings
from .crypto import Cipher
from .db.engine import make_engine
from .db.migrate import upgrade
from .db.repositories import Repository
from .errors import HubError
from .mailer import Mailer
from .registry import Registry, load_registry
from .services.catalog import CatalogService
from .services.composio import ComposioService
from .services.composio_catalog import ComposioCatalog
from .services.connections import ConnectionService
from .services.executor import MAX_INLINE_RESULT_CHARS, Executor
from .services.oauth import OAuthService
from .services.provider_apps import ProviderApps
from .tenancy import DEFAULT_TENANT

__all__ = ["Hub", "HubError", "MAX_INLINE_RESULT_CHARS", "build_hub"]

log = logging.getLogger("linkhub")


def bootstrap_admin(settings: Settings, repo: Repository) -> None:
    """Primer arranque (o actualización desde la versión de contraseña única): crea el usuario administrador
    en el tenant por defecto con LINKHUB_ADMIN_USERNAME / LINKHUB_ADMIN_PASSWORD / LINKHUB_ADMIN_EMAIL."""
    if repo.count_users():
        return
    if not settings.admin_password:
        raise RuntimeError("No hay usuarios: definí LINKHUB_ADMIN_PASSWORD para crear el primer administrador")
    repo.create_user(DEFAULT_TENANT, settings.admin_username, settings.admin_email, settings.admin_password,
                     is_admin=True)
    log.info("Usuario administrador %r creado en el tenant por defecto", settings.admin_username)


class Hub:
    def __init__(self, settings: Settings, repo: Repository, registry: Registry,
                 http: httpx.AsyncClient | None = None):
        self.settings = settings
        self.repo = repo
        self.registry = registry
        self.http = http or httpx.AsyncClient(timeout=httpx.Timeout(30.0), headers={"User-Agent": "LinkHub/2.0"})
        self.apps = ProviderApps(settings, repo, registry)
        self.composio = ComposioService(repo, self.apps, registry, self.http)
        self.composio_catalog = ComposioCatalog(self.composio, registry)
        self.catalog = CatalogService(settings, registry, repo, self.apps)
        self.catalog.composio = self.composio
        self.connections = ConnectionService(settings, registry, repo, self.http, self.apps)
        self.connections.composio = self.composio
        self.oauth = OAuthService(settings, registry, repo, self.http, self.connections, self.apps)
        self.executor = Executor(repo, self.catalog, self.connections)
        self.executor.composio_catalog = self.composio_catalog
        self.mailer: Mailer = Mailer(settings)

    # ------------------------------------------------------------------ catálogo
    def _integration(self, integration_id: str) -> Integration:
        return self.catalog.integration(integration_id)

    def connection_state(self, integ: Integration) -> dict[str, Any]:
        return self.catalog.connection_state(integ)

    def list_integrations(self, connected_only: bool = False) -> dict[str, Any]:
        return self.catalog.list_integrations(connected_only)

    def get_integration_info(self, integration_id: str) -> dict[str, Any]:
        return self.catalog.get_integration_info(integration_id)

    def list_actions(self, integration_id: str) -> dict[str, Any]:
        return self.catalog.list_actions(integration_id)

    def get_action(self, integration_id: str, action_id: str) -> dict[str, Any]:
        return self.catalog.get_action(integration_id, action_id)

    def search(self, query: str) -> dict[str, Any]:
        return self.catalog.search(query)

    # ------------------------------------------------------------------ catálogo de Composio (dinámico)
    async def resolve(self, integration_id: str) -> Integration:
        """Como _integration, pero carga el catálogo de Composio y las acciones si hace falta."""
        if self.composio_catalog.is_dynamic(integration_id) and self.composio.enabled():
            if self.registry.get(integration_id) is None:
                await self.composio_catalog.refresh(force=True)
        integ = self._integration(integration_id)
        return await self.composio_catalog.ensure_actions(integ)

    async def list_actions_async(self, integration_id: str) -> dict[str, Any]:
        await self.resolve(integration_id)
        return self.list_actions(integration_id)

    async def get_action_async(self, integration_id: str, action_id: str) -> dict[str, Any]:
        await self.resolve(integration_id)
        return self.get_action(integration_id, action_id)

    async def get_integration_info_async(self, integration_id: str) -> dict[str, Any]:
        await self.resolve(integration_id)
        return self.get_integration_info(integration_id)

    # ------------------------------------------------------------------ conexión
    def callback_url(self, provider_id: str) -> str:
        return self.oauth.callback_url(provider_id)

    def oauth_start_url(self, integration_id: str) -> str:
        return self.oauth.start_url(self._integration(integration_id))

    async def oauth_callback(self, provider_id: str, code: str, state: str) -> dict[str, Any]:
        return await self.oauth.callback(provider_id, code, state)

    def connect_app(self, integration_id: str) -> dict[str, Any]:
        integ = self._integration(integration_id)
        if integ.auth_type == "none":
            return {"integration_id": integ.id, "status": "connected",
                    "instructions": "Datos públicos: no hace falta conectar nada, usá linkhub_execute directamente."}
        if integ.auth_type == "api_key":
            return {"integration_id": integ.id, "status": "pending_user_action",
                    "connect_url": f"{self.settings.base_url}/integrations/{integ.id}",
                    "instructions": f"Abrí el link y cargá las credenciales de {integ.name} en el panel de LinkHub."}
        return {"integration_id": integ.id, "status": "pending_user_action",
                "connect_url": self.connections.connect_url(integ),
                "instructions": "Abrí el link en el navegador (sesión iniciada en el panel) y autorizá el acceso."}

    async def add_api_key_connection(self, integration_id: str, values: dict[str, str]) -> dict[str, Any]:
        return await self.connections.add_api_key_connection(self._integration(integration_id), values)

    # ------------------------------------------------------------------ ejecución
    async def execute(self, integration_id: str, action_id: str, payload: dict[str, Any] | None,
                      connection_id: int | str | None = None, idempotency_key: str | None = None,
                      confirm: bool = False) -> dict[str, Any]:
        return await self.executor.execute(integration_id, action_id, payload, connection_id,
                                           idempotency_key, confirm)

    def get_execution(self, execution_id: str, offset: int = 0,
                      limit: int = MAX_INLINE_RESULT_CHARS) -> dict[str, Any]:
        return self.executor.get_execution(execution_id, offset, limit)


def build_hub(settings: Settings, http: httpx.AsyncClient | None = None,
              registry: Registry | None = None) -> Hub:
    engine = make_engine(settings.db_url)
    if settings.auto_migrate:
        upgrade(engine)
    repo = Repository(engine, Cipher(settings.secret_keys))
    repo.ensure_tenant(DEFAULT_TENANT, "Default")
    repo.ensure_api_key(DEFAULT_TENANT, "LINKHUB_API_KEY (.env)", settings.api_key)
    moved = repo.ensure_tenant_keys()
    if moved:
        log.info("Cifrado por tenant: %d credenciales re-cifradas con la clave de su tenant", moved)
    bootstrap_admin(settings, repo)
    return Hub(settings, repo, registry or load_registry(settings.enabled_integrations), http=http)
