"""Tenant actual de la petición.

Hoy hay un solo tenant ("default"). Todas las tablas ya tienen tenant_id y todas las queries filtran por él,
así que sumar usuarios más adelante no requiere migrar datos: solo crear tenants y sus API keys.
"""

from __future__ import annotations

import contextlib
from contextvars import ContextVar
from typing import Iterator

DEFAULT_TENANT = "default"

_current: ContextVar[str] = ContextVar("linkhub_tenant", default=DEFAULT_TENANT)


def current_tenant() -> str:
    return _current.get()


def set_tenant(tenant_id: str):
    return _current.set(tenant_id)


def reset_tenant(token) -> None:
    _current.reset(token)


@contextlib.contextmanager
def use_tenant(tenant_id: str) -> Iterator[None]:
    token = _current.set(tenant_id)
    try:
        yield
    finally:
        _current.reset(token)
