"""API de servicio: LinkHub como backend de integraciones de otra app (p. ej. abcMarketing).

La app cliente autentica cada pedido con ``Authorization: Bearer <LINKHUB_SERVICE_KEY>`` y elige el tenant con
``X-LinkHub-Tenant``. Cada usuario/cliente de esa app es un tenant de LinkHub: sus credenciales quedan cifradas con
la clave de su tenant y nunca salen de LinkHub (la API no devuelve tokens).

Conectar una cuenta sin pasar por el panel de LinkHub:
1. La app pide ``POST /api/service/v1/connect-links`` con la integración y su ``return_url``.
2. Manda al navegador del usuario a la ``url`` devuelta (``/service/connect/<token>``, firmada, vence en 10 min).
3. LinkHub inicia el OAuth del proveedor (o de Composio) y, al volver, redirige a ``return_url`` con
   ``?status=connected&integration_id=…&connection_id=…`` o ``?status=error&code=…&message=…``.
"""

from __future__ import annotations

import hmac
from typing import Any
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, RedirectResponse
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pydantic import BaseModel, Field

from ...core.errors import HubError
from ...core.tenancy import use_tenant
from ..deps import hub, settings

router = APIRouter()
PREFIX = "/api/service/v1"
CONNECT_LINK_TTL = 600
_SALT = "linkhub-service-connect"


class ServiceAuthError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def _error(status: int, code: str, message: str, **details: Any) -> JSONResponse:
    return JSONResponse({"status": "failed", "error": {"code": code, "message": message, **details}},
                        status_code=status)


def _hub_error(exc: HubError) -> JSONResponse:
    status = {"unknown_integration": 404, "unknown_action": 404, "unknown_execution": 404, "not_connected": 409,
              "needs_reauth": 409, "needs_app_credentials": 409, "confirmation_required": 400,
              "invalid_input": 422, "missing_fields": 422, "credentials_rejected": 422,
              "network_error": 502, "action_failed": 502}.get(exc.code, 400)
    return JSONResponse(exc.as_dict(), status_code=status)


def _check_key(request: Request) -> None:
    expected = settings(request).service_key
    if not expected:
        raise ServiceAuthError(404, "service_api_disabled", "La API de servicio no está activada (LINKHUB_SERVICE_KEY)")
    auth = request.headers.get("authorization", "")
    given = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if not given or not hmac.compare_digest(given.encode(), expected.encode()):
        raise ServiceAuthError(401, "unauthorized", "Clave de servicio inválida o ausente")


def _tenant(request: Request) -> str:
    _check_key(request)
    tenant_id = request.headers.get("x-linkhub-tenant", "").strip()
    if not tenant_id:
        raise ServiceAuthError(400, "missing_tenant", "Falta el header X-LinkHub-Tenant")
    t = hub(request).repo.get_tenant(tenant_id)
    if not t:
        raise ServiceAuthError(404, "unknown_tenant", f"No existe el tenant {tenant_id}")
    if t["disabled_at"]:
        raise ServiceAuthError(403, "tenant_disabled", "El tenant está deshabilitado")
    return tenant_id


def _serializer(request: Request) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings(request).secret_key, salt=_SALT)


def _return_allowed(request: Request, url: str) -> bool:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return False
    origin = f"{parts.scheme}://{parts.netloc}"
    return origin in settings(request).service_return_origins


def with_params(url: str, **params: Any) -> str:
    """Agrega parámetros a la URL de retorno de la app cliente."""
    clean = {k: str(v) for k, v in params.items() if v is not None}
    return url + ("&" if "?" in url else "?") + urlencode(clean)


def _connection_view(c: dict[str, Any]) -> dict[str, Any]:
    return {"id": c["id"], "integration_id": c["integration"], "label": c["label"], "is_default": c["is_default"],
            "status": c["status"], "health_reason": c.get("health_reason"), "created_at": c.get("created_at"),
            "updated_at": c.get("updated_at")}


# ---------------------------------------------------------------------------------------------- modelos
class TenantIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class ConnectLinkIn(BaseModel):
    integration_id: str
    return_url: str


class ExecuteIn(BaseModel):
    integration_id: str
    action_id: str
    input: dict[str, Any] = Field(default_factory=dict)
    connection_id: int | None = None
    idempotency_key: str | None = Field(default=None, max_length=200)
    # La app cliente es responsable de haber obtenido la confirmación del usuario (p. ej. al programar el post).
    confirm: bool = True


# ---------------------------------------------------------------------------------------------- rutas
def _guard(fn):
    """Convierte errores de autenticación y del núcleo en respuestas JSON."""
    import functools

    @functools.wraps(fn)
    async def wrapper(request: Request, *args, **kwargs):
        try:
            return await fn(request, *args, **kwargs)
        except ServiceAuthError as exc:
            return _error(exc.status, exc.code, exc.message)
        except HubError as exc:
            return _hub_error(exc)
    return wrapper


@router.post(PREFIX + "/tenants")
@_guard
async def create_tenant(request: Request, body: TenantIn):
    _check_key(request)
    tenant_id = hub(request).repo.create_tenant(body.name)
    return JSONResponse({"tenant_id": tenant_id, "name": body.name.strip()[:200]}, status_code=201)


@router.get(PREFIX + "/integrations")
@_guard
async def list_integrations(request: Request, category: str = "", connected_only: bool = False):
    tenant = _tenant(request)
    with use_tenant(tenant):
        out = hub(request).list_integrations(connected_only)
    if category:
        out["items"] = [i for i in out["items"] if i.get("category") == category]
        out["total"] = len(out["items"])
    out.pop("composio_catalog", None)
    return out


@router.get(PREFIX + "/integrations/{integration_id}")
@_guard
async def get_integration(request: Request, integration_id: str):
    tenant = _tenant(request)
    with use_tenant(tenant):
        return await hub(request).get_integration_info_async(integration_id)


@router.get(PREFIX + "/connections")
@_guard
async def list_connections(request: Request, integration_id: str = ""):
    tenant = _tenant(request)
    conns = hub(request).repo.list_connections(tenant, integration_id or None)
    return {"items": [_connection_view(c) for c in conns], "total": len(conns)}


@router.delete(PREFIX + "/connections/{connection_id}")
@_guard
async def delete_connection(request: Request, connection_id: int):
    tenant = _tenant(request)
    h = hub(request)
    conn = next((c for c in h.repo.list_connections(tenant) if c["id"] == connection_id), None)
    if not conn:
        return _error(404, "unknown_connection", f"No existe la conexión {connection_id}")
    with use_tenant(tenant):
        full = h.repo.get_connection(tenant, conn["integration"], connection_id)
        if full and full["credentials"].get("via") == "composio" and h.composio.enabled():
            await h.composio.delete_account(full["credentials"]["connected_account_id"])
    h.repo.delete_connection(tenant, connection_id)
    return {"deleted": True, "connection_id": connection_id}


@router.post(PREFIX + "/connections/{connection_id}/default")
@_guard
async def make_default(request: Request, connection_id: int):
    tenant = _tenant(request)
    if not hub(request).repo.set_default(tenant, connection_id):
        return _error(404, "unknown_connection", f"No existe la conexión {connection_id}")
    return {"connection_id": connection_id, "is_default": True}


@router.post(PREFIX + "/connect-links")
@_guard
async def create_connect_link(request: Request, body: ConnectLinkIn):
    tenant = _tenant(request)
    h = hub(request)
    if not _return_allowed(request, body.return_url):
        return _error(400, "return_url_not_allowed",
                      "return_url debe empezar con un origen de LINKHUB_SERVICE_RETURN_ORIGINS")
    with use_tenant(tenant):
        integ = await h.resolve(body.integration_id)
    if integ.auth_type != "oauth2" and not h.composio.uses_composio(integ):
        return _error(400, "not_oauth", f"{integ.name} no se conecta con OAuth ({integ.auth_type})")
    token = _serializer(request).dumps({"t": tenant, "i": integ.id, "r": body.return_url})
    return {"url": f"{settings(request).base_url}/service/connect/{token}", "expires_in": CONNECT_LINK_TTL}


@router.get("/service/connect/{token}")
async def service_connect(request: Request, token: str):
    """Lo abre el navegador del usuario final: no necesita sesión en el panel de LinkHub."""
    if not settings(request).service_key:
        return _error(404, "service_api_disabled", "La API de servicio no está activada")
    try:
        data = _serializer(request).loads(token, max_age=CONNECT_LINK_TTL)
    except SignatureExpired:
        return _error(410, "link_expired", "El link de conexión venció; volvé a la app y empezá de nuevo")
    except BadSignature:
        return _error(400, "invalid_link", "Link de conexión inválido")
    tenant, integration_id, return_url = data["t"], data["i"], data["r"]
    if not _return_allowed(request, return_url):
        return _error(400, "return_url_not_allowed", "return_url no permitido")
    h = hub(request)
    t = h.repo.get_tenant(tenant)
    if not t or t["disabled_at"]:
        return RedirectResponse(with_params(return_url, status="error", code="tenant_disabled",
                                            integration_id=integration_id), status_code=303)
    with use_tenant(tenant):
        try:
            integ = await h.resolve(integration_id)
            if h.composio.uses_composio(integ):
                url = await h.oauth.start_composio(integ, return_to=return_url)
            else:
                url = h.oauth.start_url(integ, return_to=return_url)
        except HubError as exc:
            return RedirectResponse(with_params(return_url, status="error", code=exc.code, message=exc.message,
                                                integration_id=integration_id), status_code=303)
    return RedirectResponse(url, status_code=303)


@router.post(PREFIX + "/execute")
@_guard
async def execute(request: Request, body: ExecuteIn):
    tenant = _tenant(request)
    with use_tenant(tenant):
        return await hub(request).execute(body.integration_id, body.action_id, body.input, body.connection_id,
                                          body.idempotency_key, body.confirm)


@router.get(PREFIX + "/executions/{execution_id}")
@_guard
async def get_execution(request: Request, execution_id: str):
    tenant = _tenant(request)
    with use_tenant(tenant):
        return hub(request).get_execution(execution_id)
