"""SDK de LinkHub: lo único que necesita importar una integración o un proveedor OAuth.

Una integración vive en su propia carpeta (``app/integrations/<id>/``) y expone ``INTEGRATION``.
Un proveedor OAuth (Google, Microsoft, Meta…) vive en ``app/providers/<id>/`` y expone ``PROVIDER``.
El núcleo los descubre solo: no hace falta registrarlos a mano.
"""

from __future__ import annotations

import base64
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Literal

import httpx

SideEffect = Literal["read", "write", "delete"]
# oauth2: cada usuario conecta su cuenta iniciando sesión.
# app:    la integración usa credenciales de la plataforma cargadas en Configuración (token de bot, API key).
# none:   datos públicos, sin credenciales.
AuthType = Literal["oauth2", "app", "api_key", "none"]
Category = Literal["google", "microsoft", "social", "productivity", "developer", "other", "public"]

# En inglés: el panel las traduce (app/web/locales).
CATEGORY_LABELS: dict[str, str] = {
    "google": "Google",
    "microsoft": "Microsoft",
    "social": "Social media",
    "productivity": "Productivity",
    "developer": "Development",
    "other": "Other",
    "public": "Public data",   # conectores sin login (auth_type="none"): no se conectan, se usan directo
}


# --------------------------------------------------------------------------- errores
class ActionError(Exception):
    """Error 'esperable' de una acción (input inválido, API rechazó el pedido…)."""

    def __init__(self, message: str, *, status: int | None = None, details: Any = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.details = details
        self.retryable = retryable


class AuthExpired(ActionError):
    """El token ya no sirve: hay que reconectar la cuenta."""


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
    raise ActionError(msg, status=resp.status_code, details=body,
                      retryable=resp.status_code >= 500 or resp.status_code == 429)


# --------------------------------------------------------------------------- acciones
@dataclass
class ActionContext:
    http: httpx.AsyncClient
    credentials: dict[str, Any]
    save_credentials: Callable[[dict[str, Any]], None]
    # Configuración de la app del proveedor (client_id, client_secret y campos extra como bot_token).
    app: dict[str, Any] = field(default_factory=dict)

    def bearer(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.credentials['access_token']}"}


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


def actions(*items: Action) -> dict[str, Action]:
    """Arma el dict {id: Action} que espera Integration.actions."""
    return {a.id: a for a in items}


# --------------------------------------------------------------------------- OAuth
FinalizeFn = Callable[[httpx.AsyncClient, dict[str, Any], str, str], Awaitable[dict[str, Any]]]
RefreshFn = Callable[[httpx.AsyncClient, dict[str, Any], str, str], Awaitable[dict[str, Any]]]


def token_to_credentials(token: dict[str, Any]) -> dict[str, Any]:
    """Respuesta estándar de /token -> credenciales a guardar."""
    expires_in = token.get("expires_in")
    return {
        "access_token": token["access_token"],
        "refresh_token": token.get("refresh_token"),
        "expires_at": time.time() + int(expires_in) if expires_in else None,
        "scope": token.get("scope"),
        "token_type": token.get("token_type"),
    }


@dataclass
class AppField:
    """Campo extra que se configura en el panel para un proveedor (p. ej. el token del bot de Discord)."""

    name: str
    label: str
    secret: bool = True
    help: str = ""
    placeholder: str = ""
    required: bool = True


VerifyFn = Callable[[httpx.AsyncClient, dict[str, Any]], Awaitable[tuple[str, str]]]


@dataclass
class Provider:
    """Una app OAuth registrada UNA vez (client_id/secret) y compartida por varias integraciones."""

    id: str
    name: str
    authorize_url: str = ""
    token_url: str = ""
    developer_portal: str = ""
    # oauth2:         authorization code estándar.
    # token_fragment: el proveedor devuelve el token en el fragmento de la URL (Trello).
    # app_key:        sin login: solo campos (token de bot, API key) cargados en Configuración (Telegram, Giphy).
    kind: Literal["oauth2", "token_fragment", "app_key"] = "oauth2"
    fields: list[AppField] = field(default_factory=list)
    client_id_label: str = "Client ID"
    client_secret_label: str = "Client secret"
    uses_client_secret: bool = True
    client_id_param: str = "client_id"
    redirect_param: str = "redirect_uri"
    # Verificación propia para "Probar credenciales": (http, campos) -> (status, detalle).
    verify: VerifyFn | None = None
    # Dominios de la API del proveedor: con Composio, los pedidos a estos dominios van por su proxy.
    composio_domains: list[str] = field(default_factory=list)
    setup_steps: list[str] = field(default_factory=list)
    scope_separator: str = " "
    scope_param: str = "scope"                              # Slack usa "user_scope" para tokens de usuario
    base_scopes: list[str] = field(default_factory=list)      # se suman a los de cada integración
    test_scopes: list[str] | None = None                     # permisos mínimos para "Probar con inicio de sesión"
    # False si el /token valida el código antes que el cliente (Microsoft): ahí "Probar credenciales" no es concluyente.
    token_probe_reliable: bool = True
    client_auth: Literal["body", "basic"] = "body"           # cómo se manda client_id/secret al /token
    token_format: Literal["form", "json"] = "form"           # cuerpo del POST al /token
    send_redirect_uri: bool = True                          # algunos (Postiz) la toman de la app registrada
    pkce: bool = False
    extra_authorize_params: dict[str, str] = field(default_factory=dict)
    finalize: FinalizeFn | None = None                      # None -> token_to_credentials
    refresh: RefreshFn | None = None                        # None -> grant_type=refresh_token estándar
    refresh_before_seconds: int = 300

    async def exchange_code(self, http: httpx.AsyncClient, *, code: str, redirect_uri: str, client_id: str,
                            client_secret: str, code_verifier: str | None) -> httpx.Response:
        data = {"grant_type": "authorization_code", "code": code}
        if self.send_redirect_uri:
            data["redirect_uri"] = redirect_uri
        if code_verifier:
            data["code_verifier"] = code_verifier
        return await self._post_token(http, data, client_id, client_secret)

    async def _post_token(self, http: httpx.AsyncClient, data: dict[str, str], client_id: str,
                          client_secret: str) -> httpx.Response:
        body = self._with_client(data, client_id, client_secret)
        kwargs: dict[str, Any] = {"json": body} if self.token_format == "json" else {"data": body}
        return await http.post(self.token_url, headers=self._auth_headers(client_id, client_secret), **kwargs)

    async def default_refresh(self, http: httpx.AsyncClient, creds: dict[str, Any], client_id: str,
                              client_secret: str) -> dict[str, Any]:
        if not creds.get("refresh_token"):
            raise AuthExpired(f"{self.name} no entregó refresh_token; reconectá la cuenta")
        data = {"grant_type": "refresh_token", "refresh_token": creds["refresh_token"]}
        resp = await self._post_token(http, data, client_id, client_secret)
        if resp.status_code in (400, 401):
            raise AuthExpired(f"{self.name} rechazó el refresh_token; reconectá la cuenta", details=resp.text[:500])
        raise_for_api(resp, f"{self.name} (renovación del token)")
        new = token_to_credentials(resp.json())
        # Algunos proveedores no devuelven un refresh_token nuevo: se conserva el anterior.
        return {**creds, **{k: v for k, v in new.items() if v is not None}}

    def _with_client(self, data: dict[str, str], client_id: str, client_secret: str) -> dict[str, str]:
        if self.client_auth == "body":
            return {**data, "client_id": client_id, "client_secret": client_secret}
        return {**data, "client_id": client_id} if self.pkce else data

    def _auth_headers(self, client_id: str, client_secret: str) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.client_auth == "basic":
            raw = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
            headers["Authorization"] = f"Basic {raw}"
        return headers


# --------------------------------------------------------------------------- integraciones
@dataclass
class ApiKeyField:
    name: str
    label: str
    secret: bool = True
    help: str = ""
    placeholder: str = ""
    required: bool = True


@dataclass
class Integration:
    id: str
    name: str
    description: str
    auth_type: AuthType
    actions: dict[str, Action]
    category: Category = "other"
    color: str = "#64748b"                      # color de marca para el monograma si no hay icon.svg
    provider: str | None = None                 # id de app/providers/<id> (solo oauth2)
    scopes: list[str] = field(default_factory=list)
    extra_authorize_params: dict[str, str] = field(default_factory=dict)
    api_key_fields: list[ApiKeyField] = field(default_factory=list)
    setup_notes: str = ""
    # Valida credenciales recién obtenidas y devuelve una etiqueta legible (usuario, cuenta…).
    describe_account: Callable[[ActionContext], Awaitable[str | None]] | None = None
    # Overrides opcionales del proveedor (p. ej. Instagram canjea por un token de larga duración).
    finalize: FinalizeFn | None = None
    refresh: RefreshFn | None = None
    refresh_before_seconds: int | None = None
    keywords: list[str] = field(default_factory=list)
    # Toolkit de Composio con auth gestionada (p. ej. "gmail"): permite conectar sin registrar una app propia.
    composio_toolkit: str | None = None

    def summary(self) -> dict[str, Any]:
        return {
            "integration_id": self.id,
            "name": self.name,
            "description": self.description,
            "category": self.category,
            "auth_type": self.auth_type,
            "provider": self.provider,
            "action_count": len(self.actions),
        }


@dataclass(frozen=True)
class PlannedApp:
    """App del catálogo que todavía no está implementada (se muestra como "Próximamente")."""

    id: str
    name: str
    category: Category
    color: str = "#64748b"


__all__ = [
    "Action", "ActionContext", "ActionError", "ApiKeyField", "AppField", "AuthExpired", "AuthType", "CATEGORY_LABELS",
    "Category", "Integration", "PlannedApp", "Provider", "SideEffect", "actions", "raise_for_api",
    "token_to_credentials",
]
