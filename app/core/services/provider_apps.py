"""Credenciales de las apps de la plataforma, por proveedor.

- OAuth (Google, Microsoft, Slack…): client_id / client_secret, más campos extra si el proveedor los pide
  (por ejemplo el token del bot de Discord).
- Solo credenciales (Telegram, Giphy): los campos del proveedor (token de bot, API key).

Se configuran una vez desde el panel (Configuración → proveedor, cifradas en la base) o por variables de entorno
LINKHUB_<PROVEEDOR>_CLIENT_ID / _CLIENT_SECRET / _<CAMPO> (o _<CAMPO>_FILE), que tienen prioridad.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

from ...sdk import Provider
from ..config import Settings
from ..db.repositories import Repository
from ..registry import Registry
from ..tenancy import DEFAULT_TENANT

Source = Literal["env", "panel"]


def _env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value and os.environ.get(name + "_FILE", "").strip():
        value = Path(os.environ[name + "_FILE"].strip()).read_text().strip()
    return value


class ProviderApps:
    def __init__(self, settings: Settings, repo: Repository, registry: Registry | None = None):
        self.settings, self.repo, self.registry = settings, repo, registry

    def _prov(self, provider_id: str) -> Provider | None:
        return self.registry.providers.get(provider_id) if self.registry else None

    def _env_fields(self, provider_id: str) -> dict[str, str] | None:
        prov = self._prov(provider_id)
        out: dict[str, str] = {}
        if provider_id in self.settings.provider_apps:
            out["client_id"], out["client_secret"] = self.settings.provider_apps[provider_id]
        if prov:
            for f in prov.fields:
                v = _env(f"LINKHUB_{provider_id.upper()}_{f.name.upper()}")
                if v:
                    out[f.name] = v
            if prov.kind == "app_key":
                required = [f.name for f in prov.fields if f.required]
                return out if required and all(out.get(n) for n in required) else None
        return out if out.get("client_id") else None

    def fields(self, provider_id: str) -> dict[str, Any] | None:
        """Toda la configuración de la app (incluye secretos): para el núcleo y ctx.app, nunca para el panel."""
        env = self._env_fields(provider_id)
        if env:
            return env
        return self.repo.get_provider_fields(DEFAULT_TENANT, provider_id)

    def get(self, provider_id: str) -> tuple[str, str] | None:
        f = self.fields(provider_id)
        return (f.get("client_id", ""), f.get("client_secret", "")) if f else None

    def source(self, provider_id: str) -> Source | None:
        if self._env_fields(provider_id):
            return "env"
        if provider_id in self.repo.list_provider_apps(DEFAULT_TENANT):
            return "panel"
        return None

    def client_id(self, provider_id: str) -> str:
        app = self.get(provider_id)
        return app[0] if app else ""

    def public_values(self, provider_id: str) -> dict[str, str]:
        """Valores no secretos para precargar el formulario."""
        prov, f = self._prov(provider_id), self.fields(provider_id) or {}
        out = {"client_id": f.get("client_id", "")}
        for fld in (prov.fields if prov else []):
            if not fld.secret:
                out[fld.name] = f.get(fld.name, "")
        return out

    def save(self, provider_id: str, client_id: str, client_secret: str, extra: dict[str, str] | None = None) -> None:
        if self.source(provider_id) == "env":
            raise ValueError("Este proveedor está definido por variables de entorno en el servidor")
        self.repo.set_provider_app(DEFAULT_TENANT, provider_id, client_id, client_secret, extra)

    def delete(self, provider_id: str) -> bool:
        return self.repo.delete_provider_app(DEFAULT_TENANT, provider_id)

    def configured(self) -> set[str]:
        envs = {p for p in (self.registry.providers if self.registry else self.settings.provider_apps)
                if self._env_fields(p)}
        return envs | set(self.settings.provider_apps) | set(self.repo.list_provider_apps(DEFAULT_TENANT))
