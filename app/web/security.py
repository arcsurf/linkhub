"""Middleware de tenant: API key para /mcp (clientes MCP) y sesión para el panel web."""

from __future__ import annotations

import hmac
import time
from typing import Any

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from ..core.crypto import hash_api_key
from ..core.db.repositories import Repository
from ..core.tenancy import DEFAULT_TENANT, reset_tenant, set_tenant

CACHE_TTL = 60
TOUCH_EVERY = 300


class TenantMiddleware:
    """Resuelve el tenant de cada pedido.

    - /mcp: exige API key (header x-linkhub-api-key, x-clawlink-api-key o Authorization: Bearer). Las keys se
      guardan hasheadas en la base; se cachean 60 s en memoria para no consultar la base en cada llamada.
    - resto: el tenant sale de la sesión del panel (por ahora siempre "default").

    Tiene que ir DENTRO de SessionMiddleware (agregarlo antes con add_middleware).
    """

    def __init__(self, app: ASGIApp, repo: Repository, cache: dict | None = None, prefix: str = "/mcp"):
        self.app, self.repo, self.prefix = app, repo, prefix
        # El dict lo comparte main.py para poder vaciarlo al revocar una key.
        self._cache: dict[str, tuple[float, dict[str, Any] | None]] = cache if cache is not None else {}
        self._touched: dict[int, float] = {}

    def _resolve(self, key: str) -> dict[str, Any] | None:
        h = hash_api_key(key)
        now = time.time()
        hit = self._cache.get(h)
        if hit and hit[0] > now:
            row = hit[1]
        else:
            row = self.repo.resolve_api_key(key)
            # comparación en tiempo constante sobre el hash, por las dudas
            if row and not hmac.compare_digest(row["key_hash"], h):
                row = None
            self._cache[h] = (now + CACHE_TTL, row)
            if len(self._cache) > 10_000:
                self._cache.clear()
        if row and now - self._touched.get(row["id"], 0) > TOUCH_EVERY:
            self._touched[row["id"]] = now
            self.repo.touch_api_key(row["id"])
        return row

    def invalidate(self) -> None:
        self._cache.clear()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        tenant = DEFAULT_TENANT
        if scope["path"].startswith(self.prefix):
            headers = {k.decode().lower(): v.decode(errors="ignore") for k, v in scope["headers"]}
            given = headers.get("x-linkhub-api-key") or headers.get("x-clawlink-api-key") or ""
            auth = headers.get("authorization", "")
            if not given and auth.lower().startswith("bearer "):
                given = auth[7:].strip()
            row = self._resolve(given) if given else None
            if not row:
                resp = JSONResponse({"error": "unauthorized", "message": "API key inválida o ausente"},
                                    status_code=401)
                await resp(scope, receive, send)
                return
            tenant = row["tenant_id"]
        else:
            session = scope.get("session") or {}
            if session.get("auth") is True:
                tenant = session.get("tenant", DEFAULT_TENANT)
        token = set_tenant(tenant)
        try:
            await self.app(scope, receive, send)
        finally:
            reset_tenant(token)


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].startswith("/mcp"):
            await self.app(scope, receive, send)
            return

        async def _send(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                headers += [
                    (b"x-frame-options", b"DENY"),
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"same-origin"),
                    (b"content-security-policy",
                     b"default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
                     b"form-action 'self';frame-ancestors 'none'"),
                ]
                message["headers"] = headers
            await send(message)

        await self.app(scope, receive, _send)
