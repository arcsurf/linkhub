"""Mi cuenta (cada usuario) y administración de usuarios y tenants (solo administradores de la plataforma)."""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from ...core.crypto import password_problem
from ...core.mailer import MailError
from ..deps import (current_user, flash, hub, render, require_admin, require_csrf, require_login, start_session)
from .auth import EMAIL_RE, notify_password_changed, send_reset_email, validate_new_user

router = APIRouter()


# ---------------------------------------------------------------------- mi cuenta
@router.get("/account")
async def account_page(request: Request):
    require_login(request)
    return render(request, "account.html", active="account", me=current_user(request))


@router.post("/account/password")
async def change_password(request: Request, current: str = Form(""), password: str = Form(""),
                          password2: str = Form(""), csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    me, repo = current_user(request), hub(request).repo
    problem = (None if repo.check_password(me["id"], current) else "La contraseña actual no es correcta") \
        or (None if password == password2 else "Las contraseñas no coinciden") \
        or password_problem(password, me["username"])
    if problem:
        flash(request, "error", problem)
        return RedirectResponse("/account", status_code=303)
    repo.set_password(me["id"], password)
    start_session(request, repo.get_user(me["id"]))    # sigue logueado acá; las demás sesiones se cierran
    await notify_password_changed(request, me)
    flash(request, "ok", "Contraseña actualizada. Se cerraron las demás sesiones.")
    return RedirectResponse("/account", status_code=303)


@router.post("/account/email")
async def change_email(request: Request, email: str = Form(""), current: str = Form(""), csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    me, repo = current_user(request), hub(request).repo
    if not repo.check_password(me["id"], current):
        flash(request, "error", "La contraseña actual no es correcta")
    elif not EMAIL_RE.match(email.strip()):
        flash(request, "error", "El email no es válido")
    else:
        repo.set_email(me["id"], email)
        request.app.state.tenant_mw_invalidate()
        flash(request, "ok", "Email actualizado: ahí te llegan los links de recuperación.")
    return RedirectResponse("/account", status_code=303)


# ---------------------------------------------------------------------- administración
@router.get("/users")
async def users_page(request: Request):
    require_admin(request)
    repo = hub(request).repo
    return render(request, "users.html", active="users", users=repo.list_users(), tenants=repo.list_tenants())


@router.post("/users")
async def create_user(request: Request, tenant_mode: str = Form("new"), tenant_id: str = Form(""),
                      organization: str = Form(""), username: str = Form(""), email: str = Form(""),
                      password: str = Form(""), send_link: str = Form(""), is_admin: str = Form(""),
                      csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    require_admin(request)
    h = hub(request)
    invite = bool(send_link)
    if invite and not h.mailer.enabled:
        flash(request, "error", "El correo saliente no está configurado: poné una contraseña inicial.")
        return RedirectResponse("/users", status_code=303)
    initial = password if not invite else secrets.token_urlsafe(24)
    problem = validate_new_user(h.repo, username, email, initial)
    if not problem and tenant_mode == "existing" and not h.repo.get_tenant(tenant_id):
        problem = "Elegí un tenant existente"
    if problem:
        flash(request, "error", problem)
        return RedirectResponse("/users", status_code=303)
    tid = tenant_id if tenant_mode == "existing" else h.repo.create_tenant(organization or username)
    uid = h.repo.create_user(tid, username, email, initial, is_admin=bool(is_admin))
    msg = f"Usuario {username.strip().lower()} creado"
    if invite:
        try:
            await send_reset_email(request, h.repo.get_user(uid), by_admin=True)
            msg += f": le mandamos a {email.strip().lower()} el link para elegir su contraseña."
        except MailError as exc:
            msg += f", pero el correo falló ({exc}). Mandá el link de nuevo desde la lista."
    flash(request, "ok", msg)
    return RedirectResponse("/users", status_code=303)


def _target(request: Request, user_id: int) -> dict | None:
    user = hub(request).repo.get_user(user_id)
    if not user:
        flash(request, "error", "Ese usuario no existe")
    return user


@router.post("/users/{user_id}/reset")
async def admin_send_reset(request: Request, user_id: int, csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    require_admin(request)
    user = _target(request, user_id)
    if user:
        try:
            await send_reset_email(request, user, by_admin=True)
            flash(request, "ok", f"Link de recuperación enviado a {user['email']}")
        except MailError as exc:
            flash(request, "error", f"No se pudo mandar el correo: {exc}")
    return RedirectResponse("/users", status_code=303)


@router.post("/users/{user_id}/password")
async def admin_set_password(request: Request, user_id: int, password: str = Form(""), csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    require_admin(request)
    user = _target(request, user_id)
    if user:
        problem = password_problem(password, user["username"])
        if problem:
            flash(request, "error", problem)
        else:
            hub(request).repo.set_password(user_id, password)
            request.app.state.tenant_mw_invalidate()
            await notify_password_changed(request, user)
            flash(request, "ok", f"Contraseña de {user['username']} cambiada; sus sesiones se cerraron.")
    return RedirectResponse("/users", status_code=303)


@router.post("/users/{user_id}/toggle")
async def admin_toggle_user(request: Request, user_id: int, csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    me = require_admin(request)
    repo = hub(request).repo
    user = _target(request, user_id)
    if user:
        disable = not user["disabled_at"]
        if disable and user["id"] == me["id"]:
            flash(request, "error", "No podés deshabilitar tu propio usuario")
        elif disable and user["is_admin"] and repo.count_admins() <= 1:
            flash(request, "error", "Es el último administrador activo")
        else:
            repo.set_user_disabled(user_id, disable)
            request.app.state.tenant_mw_invalidate()
            flash(request, "ok", f"Usuario {user['username']} {'deshabilitado' if disable else 'habilitado'}")
    return RedirectResponse("/users", status_code=303)


@router.post("/tenants/{tenant_id}/toggle")
async def admin_toggle_tenant(request: Request, tenant_id: str, csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    me = require_admin(request)
    repo = hub(request).repo
    t = repo.get_tenant(tenant_id)
    if not t:
        flash(request, "error", "Ese tenant no existe")
    elif tenant_id == me["tenant_id"] and not t["disabled_at"]:
        flash(request, "error", "No podés deshabilitar tu propio tenant")
    else:
        repo.set_tenant_disabled(tenant_id, not t["disabled_at"])
        request.app.state.tenant_mw_invalidate()
        flash(request, "ok", f"Tenant {t['name']} {'habilitado' if t['disabled_at'] else 'deshabilitado'}")
    return RedirectResponse("/users", status_code=303)
