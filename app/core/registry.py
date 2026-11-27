"""Descubrimiento automático de proveedores e integraciones.

- ``app/providers/<id>/``    expone ``PROVIDER``    (sdk.Provider)
- ``app/integrations/<id>/`` expone ``INTEGRATION`` (sdk.Integration) y opcionalmente ``icon.svg``
- ``app/integrations/_catalog.py`` lista las apps "Próximamente" (``PLANNED``)

Las carpetas que empiezan con "_" se ignoran. Al cargar se valida todo, así un error en una integración
nueva se detecta al arrancar (y en los tests), no cuando alguien la usa.
"""

from __future__ import annotations

import importlib
import logging
import pkgutil
import re
from dataclasses import dataclass, field
from typing import Any
from pathlib import Path

from .. import integrations as integrations_pkg
from .. import providers as providers_pkg
from ..sdk import CATEGORY_LABELS, Integration, PlannedApp, Provider

log = logging.getLogger("linkhub")
_ID = re.compile(r"^[a-z][a-z0-9_]{0,40}$")


class RegistryError(RuntimeError):
    pass


@dataclass
class Registry:
    providers: dict[str, Provider] = field(default_factory=dict)
    integrations: dict[str, Integration] = field(default_factory=dict)
    planned: list[PlannedApp] = field(default_factory=list)
    icons: dict[str, Path] = field(default_factory=dict)

    # Búsqueda de integraciones dinámicas (catálogo de Composio); la asigna ComposioCatalog.
    fallback: Any = None

    def get(self, integration_id: str) -> Integration | None:
        integ = self.integrations.get((integration_id or "").strip().lower())
        if integ is None and self.fallback is not None:
            integ = self.fallback(integration_id)
        return integ

    def provider_for(self, integ: Integration) -> Provider | None:
        return self.providers.get(integ.provider or "")

    def integrations_of(self, provider_id: str) -> list[Integration]:
        return [i for i in self.integrations.values() if i.provider == provider_id]

    def scopes_for(self, integ: Integration) -> list[str]:
        prov = self.provider_for(integ)
        scopes = list(prov.base_scopes if prov else []) + list(integ.scopes)
        return list(dict.fromkeys(scopes))


def _iter_packages(pkg) -> list[str]:
    return sorted(m.name for m in pkgutil.iter_modules(pkg.__path__) if m.ispkg and not m.name.startswith("_"))


def load_registry(enabled: tuple[str, ...] | list[str] = ()) -> Registry:
    reg = Registry()
    for name in _iter_packages(providers_pkg):
        mod = importlib.import_module(f"{providers_pkg.__name__}.{name}")
        prov = getattr(mod, "PROVIDER", None)
        if not isinstance(prov, Provider):
            raise RegistryError(f"providers/{name} no expone PROVIDER")
        if prov.id != name:
            raise RegistryError(f"providers/{name}: PROVIDER.id debe ser '{name}' (es '{prov.id}')")
        reg.providers[prov.id] = prov

    wanted = {e.strip().lower() for e in enabled if e.strip()}
    for name in _iter_packages(integrations_pkg):
        if wanted and name not in wanted:
            continue
        mod = importlib.import_module(f"{integrations_pkg.__name__}.{name}")
        integ = getattr(mod, "INTEGRATION", None)
        if not isinstance(integ, Integration):
            raise RegistryError(f"integrations/{name} no expone INTEGRATION")
        _validate(integ, name, reg)
        reg.integrations[integ.id] = integ
        icon = Path(mod.__file__).parent / "icon.svg"
        if icon.is_file():
            reg.icons[integ.id] = icon

    try:
        catalog = importlib.import_module(f"{integrations_pkg.__name__}._catalog")
        reg.planned = [p for p in getattr(catalog, "PLANNED", []) if p.id not in reg.integrations]
    except ModuleNotFoundError:
        pass
    icons_dir = Path(integrations_pkg.__file__).parent / "_icons"
    for p in reg.planned:
        icon = icons_dir / f"{p.id}.svg"
        if icon.is_file():
            reg.icons[p.id] = icon
    log.info("Registro: %d proveedores, %d integraciones, %d planificadas",
             len(reg.providers), len(reg.integrations), len(reg.planned))
    return reg


def _validate(integ: Integration, folder: str, reg: Registry) -> None:
    where = f"integrations/{folder}"
    if integ.id != folder:
        raise RegistryError(f"{where}: INTEGRATION.id debe ser '{folder}' (es '{integ.id}')")
    if not _ID.match(integ.id):
        raise RegistryError(f"{where}: id inválido (minúsculas, números y _)")
    if integ.category not in CATEGORY_LABELS:
        raise RegistryError(f"{where}: categoría desconocida '{integ.category}'")
    if integ.auth_type in ("oauth2", "app"):
        if integ.provider not in reg.providers:
            raise RegistryError(f"{where}: el proveedor '{integ.provider}' no existe en app/providers/")
        kind = reg.providers[integ.provider].kind
        if (integ.auth_type == "app") != (kind == "app_key"):
            raise RegistryError(f"{where}: auth_type='app' va con proveedores kind='app_key' (y oauth2 con OAuth)")
    elif integ.provider:
        raise RegistryError(f"{where}: solo las integraciones oauth2/app llevan provider")
    if integ.auth_type == "none":
        if integ.category != "public" or integ.scopes or integ.api_key_fields:
            raise RegistryError(f"{where}: auth_type=none va con category='public', sin scopes ni credenciales")
        if any(a.side_effect != "read" for a in integ.actions.values()):
            raise RegistryError(f"{where}: un conector de datos públicos solo puede tener acciones de lectura")
    elif integ.category == "public":
        raise RegistryError(f"{where}: category='public' es solo para conectores sin login (auth_type='none')")
    if integ.auth_type == "api_key" and not integ.api_key_fields:
        raise RegistryError(f"{where}: auth_type=api_key necesita api_key_fields")
    if not integ.actions:
        raise RegistryError(f"{where}: no tiene acciones")
    for aid, action in integ.actions.items():
        if aid != action.id:
            raise RegistryError(f"{where}: la acción '{action.id}' está registrada como '{aid}'")
        schema = action.input_schema
        if schema.get("type") != "object" or not isinstance(schema.get("properties", {}), dict):
            raise RegistryError(f"{where}.{aid}: input_schema debe ser un objeto JSON Schema")
        missing = set(schema.get("required", [])) - set(schema.get("properties", {}))
        if missing:
            raise RegistryError(f"{where}.{aid}: required menciona campos que no están en properties: {missing}")
        if action.side_effect not in ("read", "write", "delete"):
            raise RegistryError(f"{where}.{aid}: side_effect inválido")
