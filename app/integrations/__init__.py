"""Registro de integraciones disponibles. Para sumar una app nueva, creá un módulo con INTEGRATION y agregalo acá."""

from __future__ import annotations

from .base import Integration
from .github import INTEGRATION as GITHUB
from .instagram import INTEGRATION as INSTAGRAM
from .linkedin import INTEGRATION as LINKEDIN

REGISTRY: dict[str, Integration] = {i.id: i for i in (LINKEDIN, INSTAGRAM, GITHUB)}


def get_integration(integration_id: str) -> Integration | None:
    return REGISTRY.get((integration_id or "").strip().lower())
