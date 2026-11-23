"""Base de las integraciones: cada app declara cómo se autentica y qué acciones expone."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Literal

import httpx

SideEffect = Literal["read", "write", "delete"]


class ActionError(Exception):
    """Error 'esperable' de una acción (input inválido, API rechazó el pedido…)."""

    def __init__(self, message: str, *, status: int | None = None, details: Any = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.details = details
        self.retryable = retryable


class AuthExpired(ActionError):
    """El token ya no sirve: hay que reconectar la cuenta."""


@dataclass
class ActionContext:
    http: httpx.AsyncClient
    credentials: dict[str, Any]
    save_credentials: Callable[[dict[str, Any]], None]


Handler = Callable[[ActionContext, dict[str, Any]], Awaitable[Any]]


@dataclass
class Action:
    id: str
    description: str
    side_effect: SideEffect
    input_schema: dict[str, Any]
    handler: Handler
    preconditions: list[str] = field(default_factory=list)

    @property
    def requires_confirmation(self) -> bool:
        return self.side_effect != "read"

    def summary(self) -> dict[str, Any]:
        return {
            "action_id": self.id,
            "description": self.description,
            "side_effect_level": self.side_effect,
            "requires_confirmation": self.requires_confirmation,
        }

    def full(self, integration_id: str) -> dict[str, Any]:
        props = self.input_schema.get("properties", {})
        required = self.input_schema.get("required", [])
        return {
            **self.summary(),
            "integration_id": integration_id,
            "input_summary": {"required": required, "optional": [k for k in props if k not in required]},
            "input_schema": self.input_schema,
            "preconditions": self.preconditions,
        }


@dataclass
class OAuthConfig:
    authorize_url: str
    token_url: str
    scopes: list[str]
    scope_separator: str = " "
    extra_authorize_params: dict[str, str] = field(default_factory=dict)
    developer_portal: str = ""
    # Convierte la respuesta del token en credenciales a guardar (p. ej. canjear por token de larga duración).
    finalize: Callable[[httpx.AsyncClient, dict[str, Any], str, str], Awaitable[dict[str, Any]]] | None = None


@dataclass
class ApiKeyField:
    name: str
    label: str
    secret: bool = True
    help: str = ""


@dataclass
class Integration:
    id: str
    name: str
    description: str
    auth_type: Literal["oauth2", "api_key"]
    actions: dict[str, Action]
    oauth: OAuthConfig | None = None
    api_key_fields: list[ApiKeyField] = field(default_factory=list)
    setup_notes: str = ""
    # Valida unas credenciales recién cargadas y devuelve una etiqueta legible (usuario, cuenta…).
    describe_account: Callable[[ActionContext], Awaitable[str | None]] | None = None
    # Renueva el token antes de que venza: (http, credenciales, client_id, client_secret) -> credenciales nuevas.
    refresh: Callable[[httpx.AsyncClient, dict[str, Any], str, str], Awaitable[dict[str, Any]]] | None = None
    refresh_before_seconds: int = 7 * 24 * 3600

    def summary(self) -> dict[str, Any]:
        return {
            "integration_id": self.id,
            "name": self.name,
            "description": self.description,
            "auth_type": self.auth_type,
            "action_count": len(self.actions),
        }


def raise_for_api(resp: httpx.Response, provider: str) -> None:
    """Traduce errores HTTP de la API remota a ActionError/AuthExpired con el cuerpo real."""
    if resp.is_success:
        return
    try:
        body: Any = resp.json()
    except ValueError:
        body = resp.text[:2000]
    msg = f"{provider} respondió {resp.status_code}"
    if resp.status_code == 401:
        raise AuthExpired(msg + ": token inválido o vencido, reconectá la cuenta", status=401, details=body)
    raise ActionError(msg, status=resp.status_code, details=body, retryable=resp.status_code >= 500 or resp.status_code == 429)
