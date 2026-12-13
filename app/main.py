"""Aplicación principal: panel web (FastAPI) + servidor MCP montado en /mcp.

Arranque local:  uvicorn app.main:create_app --factory --port 8080
"""

from __future__ import annotations

import contextlib
import logging
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import __version__
from .core.config import Settings, load_settings
from .core.hub import Hub, build_hub
from .core.logging import setup_logging
from .mcp.server import build_mcp
from .web.deps import Forbidden, LoginRequired
from .web.routes import auth, connections, install, logs, public, settings as settings_routes, users
from .web.routes import composio as composio_routes
from .web.routes import service as service_routes
from .web.security import SecurityHeadersMiddleware, TenantMiddleware

log = logging.getLogger("linkhub")


def create_app(settings: Settings | None = None, hub: Hub | None = None) -> FastAPI:
    settings = settings or load_settings()
    setup_logging(settings.log_format)
    hub = hub or build_hub(settings)
    (settings.data_dir / "media").mkdir(parents=True, exist_ok=True)
    mcp = build_mcp(hub)
    mcp_app = mcp.streamable_http_app()

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI):
        if settings.execution_retention_days > 0:
            purged = hub.repo.purge_executions(time.time() - settings.execution_retention_days * 86400)
            if purged:
                log.info("Historial: %d ejecuciones viejas borradas", purged)
        if hub.composio.enabled():
            try:
                await hub.composio_catalog.refresh()
            except Exception as exc:  # noqa: BLE001 - el catálogo de Composio es opcional; no frena el arranque
                log.warning("No se pudo cargar el catálogo de Composio: %s", exc)
        async with mcp.session_manager.run():
            log.info("LinkHub %s listo en %s (MCP en %s/mcp)", __version__, settings.base_url, settings.base_url)
            yield
        await hub.http.aclose()

    app = FastAPI(title="LinkHub", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url=None)
    app.state.hub = hub
    app.state.settings = settings
    key_cache: dict = {}
    app.state.tenant_mw_invalidate = key_cache.clear

    # Orden: el último agregado es el más externo. Session -> Tenant -> SecurityHeaders -> app
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(TenantMiddleware, repo=hub.repo, cache=key_cache)
    app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, session_cookie="linkhub_session",
                       same_site="lax", https_only=settings.https, max_age=12 * 3600)

    @app.exception_handler(LoginRequired)
    async def _login_required(request: Request, _: LoginRequired):
        return RedirectResponse("/login", status_code=303)

    @app.exception_handler(Forbidden)
    async def _forbidden(request: Request, _: Forbidden):
        return JSONResponse({"error": "forbidden", "message": "Administrators only"}, status_code=403)

    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        return {"status": "ok", "version": __version__, "integrations": sorted(hub.registry.integrations)}

    @app.get("/readyz")
    async def readyz():
        try:
            hub.repo.ping()
        except Exception as exc:  # noqa: BLE001 - cualquier fallo de la base = no listo
            return JSONResponse({"status": "unavailable", "error": type(exc).__name__}, status_code=503)
        return {"status": "ready"}

    app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "web" / "static")), name="static")
    for module in (auth, connections, public, settings_routes, logs, install, users, composio_routes, service_routes):
        app.include_router(module.router)

    # El servidor MCP va al final: atiende /mcp.
    app.mount("/", mcp_app)
    return app
