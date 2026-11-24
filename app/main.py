"""Aplicación principal: panel web (FastAPI) + servidor MCP montado en /mcp."""

from __future__ import annotations

import contextlib
import hmac
import logging
import secrets
import time
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from . import __version__
from .config import Settings, load_settings
from .hub import Hub, HubError
from .integrations import REGISTRY
from .mcp_server import build_mcp
from .store import Store

log = logging.getLogger("linkhub")
TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
TEMPLATES.env.filters["ts"] = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t)) if t else ""


class ApiKeyMiddleware:
    """Protege /mcp con la API key (header x-linkhub-api-key, x-clawlink-api-key o Authorization: Bearer)."""

    def __init__(self, app: ASGIApp, api_key: str, prefix: str = "/mcp"):
        self.app, self.api_key, self.prefix = app, api_key.encode(), prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].startswith(self.prefix):
            headers = {k.decode().lower(): v for k, v in scope["headers"]}
            given = headers.get("x-linkhub-api-key") or headers.get("x-clawlink-api-key") or b""
            auth = headers.get("authorization", b"")
            if not given and auth.lower().startswith(b"bearer "):
                given = auth[7:].strip()
            if not given or not hmac.compare_digest(given, self.api_key):
                resp = JSONResponse({"error": "unauthorized", "message": "API key inválida o ausente"}, status_code=401)
                await resp(scope, receive, send)
                return
        await self.app(scope, receive, send)


class LoginThrottle:
    def __init__(self, max_failures: int = 5, window: int = 300):
        self.max, self.window, self.fails = max_failures, window, {}

    def blocked(self, ip: str) -> bool:
        now = time.time()
        self.fails[ip] = [t for t in self.fails.get(ip, []) if now - t < self.window]
        return len(self.fails[ip]) >= self.max

    def fail(self, ip: str) -> None:
        self.fails.setdefault(ip, []).append(time.time())


def create_app(settings: Settings | None = None, hub: Hub | None = None) -> FastAPI:
    settings = settings or load_settings()
    hub = hub or Hub(settings, Store(settings.db_path, settings.secret_key))
    (settings.data_dir / "media").mkdir(exist_ok=True)
    mcp = build_mcp(hub)
    mcp_app = mcp.streamable_http_app()
    throttle = LoginThrottle()

    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI):
        async with mcp.session_manager.run():
            log.info("LinkHub %s listo en %s (MCP en %s/mcp)", __version__, settings.base_url, settings.base_url)
            yield
        await hub.http.aclose()

    app = FastAPI(title="LinkHub", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.hub = hub
    app.add_middleware(SessionMiddleware, secret_key=settings.secret_key, session_cookie="linkhub_session",
                       same_site="lax", https_only=settings.base_url.startswith("https://"), max_age=12 * 3600)
    app.add_middleware(ApiKeyMiddleware, api_key=settings.api_key)

    # ------------------------------------------------------------ helpers
    def logged_in(request: Request) -> bool:
        return request.session.get("auth") is True

    def csrf(request: Request) -> str:
        tok = request.session.get("csrf")
        if not tok:
            tok = request.session["csrf"] = secrets.token_urlsafe(24)
        return tok

    def check_csrf(request: Request, token: str) -> bool:
        return bool(token) and hmac.compare_digest(token, request.session.get("csrf", ""))

    def render(request: Request, name: str, **ctx: Any) -> HTMLResponse:
        ctx.update(request=request, csrf=csrf(request), version=__version__, base_url=settings.base_url,
                   flash=request.session.pop("flash", None))
        return TEMPLATES.TemplateResponse(request, name, ctx)

    def flash(request: Request, kind: str, msg: str) -> None:
        request.session["flash"] = {"kind": kind, "msg": msg}

    def need_login(request: Request) -> RedirectResponse:
        request.session["next"] = str(request.url.path) + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse("/login", status_code=303)

    # ------------------------------------------------------------ rutas públicas
    @app.get("/healthz")
    async def healthz() -> dict[str, Any]:
        return {"status": "ok", "version": __version__, "integrations": sorted(REGISTRY)}

    @app.get("/login", response_class=HTMLResponse)
    async def login_form(request: Request):
        return render(request, "login.html")

    @app.post("/login")
    async def login(request: Request, password: str = Form(...), csrf_token: str = Form("")):
        ip = request.client.host if request.client else "?"
        if throttle.blocked(ip):
            flash(request, "error", "Demasiados intentos fallidos. Esperá 5 minutos.")
            return RedirectResponse("/login", status_code=303)
        if not check_csrf(request, csrf_token) or not hmac.compare_digest(password.encode(), settings.admin_password.encode()):
            throttle.fail(ip)
            flash(request, "error", "Contraseña incorrecta")
            return RedirectResponse("/login", status_code=303)
        nxt = request.session.pop("next", "/")
        request.session.clear()
        request.session["auth"] = True
        return RedirectResponse(nxt if nxt.startswith("/") and not nxt.startswith("//") else "/", status_code=303)

    @app.post("/logout")
    async def logout(request: Request):
        request.session.clear()
        return RedirectResponse("/login", status_code=303)

    # ------------------------------------------------------------ panel
    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request):
        if not logged_in(request):
            return need_login(request)
        items = hub.list_integrations()["items"]
        return render(request, "index.html", items=items, mcp_url=f"{settings.base_url}/mcp")

    @app.get("/integrations/{integration_id}", response_class=HTMLResponse)
    async def integration_page(request: Request, integration_id: str):
        if not logged_in(request):
            return need_login(request)
        integ = REGISTRY.get(integration_id)
        if not integ:
            return Response("No existe esa integración", status_code=404)
        app_creds = hub.store.get_oauth_app(integ.id)
        return render(
            request, "integration.html", integ=integ, state=hub.connection_state(integ),
            connections=hub.store.list_connections(integ.id), callback_url=hub.callback_url(integ.id),
            client_id=app_creds[0] if app_creds else "", has_secret=bool(app_creds),
        )

    @app.post("/integrations/{integration_id}/app")
    async def save_app(request: Request, integration_id: str, client_id: str = Form(...),
                       client_secret: str = Form(""), csrf_token: str = Form("")):
        if not logged_in(request) or not check_csrf(request, csrf_token):
            return need_login(request)
        current = hub.store.get_oauth_app(integration_id)
        secret = client_secret.strip() or (current[1] if current else "")
        if not client_id.strip() or not secret:
            flash(request, "error", "client_id y client_secret son obligatorios")
        else:
            hub.store.set_oauth_app(integration_id, client_id.strip(), secret)
            flash(request, "ok", "Credenciales de la app guardadas (cifradas)")
        return RedirectResponse(f"/integrations/{integration_id}", status_code=303)

    @app.post("/integrations/{integration_id}/apikey")
    async def save_api_key(request: Request, integration_id: str, csrf_token: str = Form("")):
        if not logged_in(request) or not check_csrf(request, csrf_token):
            return need_login(request)
        form = await request.form()
        try:
            res = await hub.add_api_key_connection(integration_id, {k: str(v) for k, v in form.items()})
            flash(request, "ok", f"Conectado: {res['account_label'] or 'cuenta #' + str(res['connection_id'])}")
        except HubError as exc:
            flash(request, "error", exc.message)
        return RedirectResponse(f"/integrations/{integration_id}", status_code=303)

    @app.get("/connect/{integration_id}")
    async def connect(request: Request, integration_id: str):
        if not logged_in(request):
            return need_login(request)
        try:
            return RedirectResponse(hub.oauth_start_url(integration_id), status_code=303)
        except HubError as exc:
            flash(request, "error", exc.message)
            return RedirectResponse(f"/integrations/{integration_id}", status_code=303)

    @app.get("/oauth/callback/{integration_id}")
    async def oauth_callback(request: Request, integration_id: str, code: str = "", state: str = "",
                             error: str = "", error_description: str = ""):
        if not logged_in(request):
            hub.record_oauth_event(integration_id, "callback_without_session",
                                   "Volvió de la autorización sin sesión del panel (cookie no enviada o vencida); "
                                   "se pidió login y se reintentará el callback")
            return need_login(request)
        if error or not code:
            msg = f"Autorización cancelada o rechazada por {integration_id}: {error} {error_description}".strip()
            integ = REGISTRY.get(integration_id)
            if error in ("invalid_scope_error", "invalid_scope") and integ and integ.oauth:
                msg += (f". La app no tiene habilitados todos los permisos que pide LinkHub "
                        f"({', '.join(integ.oauth.scopes)}). Revisá los productos de la app: {integ.setup_notes}")
            hub.record_oauth_event(integration_id, "provider_error", msg)
            flash(request, "error", msg)
            return RedirectResponse(f"/integrations/{integration_id}", status_code=303)
        try:
            res = await hub.oauth_callback(integration_id, code.split("#")[0], state)
            flash(request, "ok", f"Conectado: {res['account_label'] or 'cuenta #' + str(res['connection_id'])}")
        except HubError as exc:
            flash(request, "error", f"{exc.message} {exc.details.get('body', '')}".strip())
        return RedirectResponse(f"/integrations/{integration_id}", status_code=303)

    @app.post("/connections/{connection_id}/delete")
    async def delete_connection(request: Request, connection_id: int, integration_id: str = Form(...),
                                csrf_token: str = Form("")):
        if not logged_in(request) or not check_csrf(request, csrf_token):
            return need_login(request)
        hub.store.delete_connection(connection_id)
        flash(request, "ok", "Conexión eliminada y credenciales borradas")
        return RedirectResponse(f"/integrations/{integration_id}", status_code=303)

    @app.get("/executions", response_class=HTMLResponse)
    async def executions(request: Request):
        if not logged_in(request):
            return need_login(request)
        return render(request, "executions.html", executions=hub.store.recent_executions(100))

    # El servidor MCP va al final: atiende /mcp y cualquier ruta que no matchee arriba.
    app.mount("/", mcp_app)
    return app
