from __future__ import annotations

import hmac

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from ...core.tenancy import DEFAULT_TENANT
from ..deps import check_csrf, flash, hub, logged_in, render, settings

router = APIRouter()

MAX_FAILURES = 5
WINDOW = 300


@router.get("/login")
async def login_form(request: Request):
    if logged_in(request):
        return RedirectResponse("/", status_code=303)
    return render(request, "login.html")


@router.post("/login")
async def login(request: Request, password: str = Form(...), csrf_token: str = Form("")):
    repo = hub(request).repo
    ip = request.client.host if request.client else "?"
    if repo.login_failures(ip, WINDOW) >= MAX_FAILURES:
        flash(request, "error", "Demasiados intentos fallidos. Esperá 5 minutos.")
        return RedirectResponse("/login", status_code=303)
    if not check_csrf(request, csrf_token) or not hmac.compare_digest(
            password.encode(), settings(request).admin_password.encode()):
        repo.record_login_failure(ip, WINDOW)
        flash(request, "error", "Contraseña incorrecta")
        return RedirectResponse("/login", status_code=303)
    repo.clear_login_failures(ip)
    nxt = request.session.pop("next", "/")
    request.session.clear()
    request.session.update(auth=True, tenant=DEFAULT_TENANT)
    return RedirectResponse(nxt if nxt.startswith("/") and not nxt.startswith("//") else "/", status_code=303)


@router.post("/logout")
async def logout(request: Request, csrf_token: str = Form("")):
    if check_csrf(request, csrf_token):
        request.session.clear()
    return RedirectResponse("/login", status_code=303)
