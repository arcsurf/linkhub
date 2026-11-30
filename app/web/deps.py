"""Utilidades compartidas por las rutas del panel: render, CSRF, flash y login obligatorio."""

from __future__ import annotations

import hmac
import secrets
import time
from pathlib import Path
from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from jinja2 import pass_context

from .. import __version__
from ..core.config import Settings
from ..core.hub import Hub
from .i18n import LANGUAGES, N_, request_language, translate, translate_html

TEMPLATES = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
TEMPLATES.env.filters["ts"] = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t)) if t else ""


@pass_context
def _ago(ctx: Any, t: float | None) -> str:
    _ = ctx["_"]
    if not t:
        return _(N_("never"))
    d = max(0, time.time() - t)
    for size, unit in ((86400, "d"), (3600, "h"), (60, "min")):
        if d >= size:
            return _(N_("{n} {unit} ago"), n=int(d // size), unit=unit)
    return _(N_("just now"))


TEMPLATES.env.filters["ago"] = _ago


class LoginRequired(Exception):
    """Se convierte en un redirect a /login (ver main.py)."""


def hub(request: Request) -> Hub:
    return request.app.state.hub


def settings(request: Request) -> Settings:
    return request.app.state.settings


def logged_in(request: Request) -> bool:
    # TenantMiddleware valida la sesión contra la base y deja el usuario en request.state.user
    return request.session.get("auth") is True and current_user(request) is not None


def current_user(request: Request) -> dict[str, Any] | None:
    return getattr(request.state, "user", None)


def start_session(request: Request, user: dict[str, Any]) -> None:
    """Sesión nueva (evita fijación de sesión): solo el id, el tenant y la marca del último cambio de clave."""
    request.session.clear()
    request.session.update(auth=True, uid=int(user["id"]), tenant=user["tenant_id"],
                           pwv=float(user["password_changed_at"]))
    request.app.state.tenant_mw_invalidate()


class Forbidden(Exception):
    """Se convierte en un 403 (ver main.py)."""


def require_admin(request: Request) -> dict[str, Any]:
    require_login(request)
    user = current_user(request)
    if not user or not user["is_admin"]:
        raise Forbidden()
    return user


def require_login(request: Request) -> None:
    if not logged_in(request):
        request.session["next"] = str(request.url.path) + (f"?{request.url.query}" if request.url.query else "")
        raise LoginRequired()


def csrf_token(request: Request) -> str:
    tok = request.session.get("csrf")
    if not tok:
        tok = request.session["csrf"] = secrets.token_urlsafe(24)
    return tok


def check_csrf(request: Request, token: str) -> bool:
    return bool(token) and hmac.compare_digest(token, request.session.get("csrf", ""))


def require_csrf(request: Request, token: str) -> None:
    require_login(request)
    if not check_csrf(request, token):
        flash(request, "error", N_("The form session expired; please try again"))
        raise LoginRequired()


def flash(request: Request, kind: str, msg: str, **params: Any) -> None:
    """``msg`` is English (the catalog key) with ``{params}``; it is translated when the page is rendered."""
    request.session["flash"] = {"kind": kind, "msg": msg, "params": {k: str(v) for k, v in params.items()}}


def lang(request: Request) -> str:
    return request_language(request, settings(request).language)


def gettext(request: Request):
    code = lang(request)
    return lambda msg, **params: translate(code, msg, **params)


def render(request: Request, name: str, active: str = "", **ctx: Any) -> HTMLResponse:
    s = settings(request)
    code = lang(request)
    _ = gettext(request)
    fl = request.session.pop("flash", None)
    if fl:
        fl = {"kind": fl["kind"], "msg": _(fl["msg"], **(fl.get("params") or {}))}
    ctx.update(request=request, csrf=csrf_token(request), version=__version__, base_url=s.base_url,
               flash=fl, active=active, user=current_user(request), _=_, _h=lambda msg, **p: translate_html(code, msg, **p), lang=code, languages=LANGUAGES,
               email_enabled=hub(request).mailer.enabled, allow_signup=s.allow_signup)
    return TEMPLATES.TemplateResponse(request, name, ctx)
