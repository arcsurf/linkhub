"""Credenciales de las apps OAuth de la plataforma (client_id / client_secret por proveedor).

Se configuran una vez por proveedor, de dos formas:
- desde el panel (Configuración → proveedor): se guardan cifradas en la base (tabla provider_apps);
- por variables de entorno LINKHUB_<PROVEEDOR>_CLIENT_ID / _CLIENT_SECRET (o _CLIENT_SECRET_FILE), útil en la nube.
  Si están definidas, tienen prioridad y el panel no deja editarlas.

Después, conectar una cuenta es solo iniciar sesión en el proveedor.
"""

from __future__ import annotations

from typing import Literal

from ..config import Settings
from ..db.repositories import Repository
from ..tenancy import DEFAULT_TENANT

Source = Literal["env", "panel"]


class ProviderApps:
    def __init__(self, settings: Settings, repo: Repository):
        self.settings, self.repo = settings, repo

    def get(self, provider_id: str) -> tuple[str, str] | None:
        return self.settings.provider_apps.get(provider_id) or self.repo.get_provider_app(DEFAULT_TENANT, provider_id)

    def source(self, provider_id: str) -> Source | None:
        if provider_id in self.settings.provider_apps:
            return "env"
        if provider_id in self.repo.list_provider_apps(DEFAULT_TENANT):
            return "panel"
        return None

    def client_id(self, provider_id: str) -> str:
        app = self.get(provider_id)
        return app[0] if app else ""

    def save(self, provider_id: str, client_id: str, client_secret: str) -> None:
        if provider_id in self.settings.provider_apps:
            raise ValueError("Este proveedor está definido por variables de entorno en el servidor")
        self.repo.set_provider_app(DEFAULT_TENANT, provider_id, client_id, client_secret)

    def delete(self, provider_id: str) -> bool:
        return self.repo.delete_provider_app(DEFAULT_TENANT, provider_id)

    def configured(self) -> set[str]:
        return set(self.settings.provider_apps) | set(self.repo.list_provider_apps(DEFAULT_TENANT))
