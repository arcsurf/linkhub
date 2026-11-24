"""Credenciales de las apps OAuth de la plataforma (client_id / client_secret por proveedor).

Las configura quien opera LinkHub, una sola vez, por variables de entorno (o *_FILE, para Docker o Kubernetes
secrets): LINKHUB_GOOGLE_CLIENT_ID / LINKHUB_GOOGLE_CLIENT_SECRET, etc. Los usuarios nunca las ven ni las cargan:
tocan "+" en una app, inician sesión en el proveedor y listo.

Compatibilidad: las apps cargadas desde el panel en versiones anteriores (tabla provider_apps, cifradas) se
siguen usando si no hay variables de entorno para ese proveedor.
"""

from __future__ import annotations

from typing import Literal

from ..config import Settings
from ..db.repositories import Repository
from ..tenancy import DEFAULT_TENANT

Source = Literal["env", "legacy"]


class ProviderApps:
    def __init__(self, settings: Settings, repo: Repository):
        self.settings, self.repo = settings, repo

    def get(self, provider_id: str) -> tuple[str, str] | None:
        return self.settings.provider_apps.get(provider_id) or self.repo.get_provider_app(DEFAULT_TENANT, provider_id)

    def source(self, provider_id: str) -> Source | None:
        if provider_id in self.settings.provider_apps:
            return "env"
        if provider_id in self.repo.list_provider_apps(DEFAULT_TENANT):
            return "legacy"
        return None

    def configured(self) -> set[str]:
        return set(self.settings.provider_apps) | set(self.repo.list_provider_apps(DEFAULT_TENANT))
