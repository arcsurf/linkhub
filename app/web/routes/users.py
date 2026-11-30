"""Mi cuenta (cada usuario) y administración de usuarios y tenants (solo administradores de la plataforma)."""

from __future__ import annotations

import secrets

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from ...core.crypto import password_problem
from ...core.mailer import MailError
from ..deps import (current_user, flash, hub, render, require_admin, require_csrf, require_login, start_session)
from ..i18n import N_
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
    problem = (None if repo.check_password(me["id"], current) else N_("The current password is not correct")) \
        or (None if password == password2 else N_("Passwords do not match")) \
        or password_problem(password, me["username"])
    if problem:
        flash(request, "error", problem)
        return RedirectResponse("/account", status_code=303)
    repo.set_password(me["id"], password)
    start_session(request, repo.get_user(me["id"]))    # sigue logueado acá; las demás sesiones se cierran
    await notify_password_changed(request, me)
    flash(request, "ok", N_("Password updated. Your other sessions were signed out."))
    return RedirectResponse("/account", status_code=303)


@router.post("/account/email")
async def change_email(request: Request, email: str = Form(""), current: str = Form(""), csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    me, repo = current_user(request), hub(request).repo
    if not repo.check_password(me["id"], current):
        flash(request, "error", N_("The current password is not correct"))
    elif not EMAIL_RE.match(email.strip()):
        flash(request, "error", N_("The email is not valid"))
    else:
        repo.set_email(me["id"], email)
        request.app.state.tenant_mw_invalidate()
        flash(request, "ok", N_("Email updated: recovery links will be sent there."))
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
        flash(request, "error", N_("Outgoing email is not configured: set an initial password."))
        return RedirectResponse("/users", status_code=303)
    initial = password if not invite else secrets.token_urlsafe(24)
    problem = validate_new_user(h.repo, username, email, initial)
    if not problem and tenant_mode == "existing" and not h.repo.get_tenant(tenant_id):
        problem = N_("Choose an existing space")
    if problem:
        flash(request, "error", problem)
        return RedirectResponse("/users", status_code=303)
    tid = tenant_id if tenant_mode == "existing" else h.repo.create_tenant(organization or username)
    uid = h.repo.create_user(tid, username, email, initial, is_admin=bool(is_admin))
    msg, error = N_("User {name} created"), ""
    if invite:
        try:
            await send_reset_email(request, h.repo.get_user(uid), by_admin=True)
            msg = N_("User {name} created: we sent {email} the link to choose their password.")
        except MailError as exc:
            msg, error = N_("User {name} created, but the email failed ({error}). Send the link again from the list."), exc
    flash(request, "ok", msg, name=username.strip().lower(), email=email.strip().lower(), error=error)
    return RedirectResponse("/users", status_code=303)


def _target(request: Request, user_id: int) -> dict | None:
    user = hub(request).repo.get_user(user_id)
    if not user:
        flash(request, "error", N_("That user does not exist"))
    return user


@router.post("/users/{user_id}/reset")
async def admin_send_reset(request: Request, user_id: int, csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    require_admin(request)
    user = _target(request, user_id)
    if user:
        try:
            await send_reset_email(request, user, by_admin=True)
            flash(request, "ok", N_("Recovery link sent to {email}"), email=user["email"])
        except MailError as exc:
            flash(request, "error", N_("Could not send the email: {error}"), error=exc)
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
            flash(request, "ok", N_("Password for {name} changed; their sessions were signed out."), name=user["username"])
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
            flash(request, "error", N_("You cannot disable your own user"))
        elif disable and user["is_admin"] and repo.count_admins() <= 1:
            flash(request, "error", N_("This is the last active administrator"))
        else:
            repo.set_user_disabled(user_id, disable)
            request.app.state.tenant_mw_invalidate()
            flash(request, "ok", N_("User {name} disabled") if disable else N_("User {name} enabled"), name=user["username"])
    return RedirectResponse("/users", status_code=303)


@router.post("/tenants/{tenant_id}/toggle")
async def admin_toggle_tenant(request: Request, tenant_id: str, csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    me = require_admin(request)
    repo = hub(request).repo
    t = repo.get_tenant(tenant_id)
    if not t:
        flash(request, "error", N_("That space does not exist"))
    elif tenant_id == me["tenant_id"] and not t["disabled_at"]:
        flash(request, "error", N_("You cannot disable your own space"))
    else:
        repo.set_tenant_disabled(tenant_id, not t["disabled_at"])
        request.app.state.tenant_mw_invalidate()
        flash(request, "ok", N_("Space {name} enabled") if t["disabled_at"] else N_("Space {name} disabled"), name=t["name"])
    return RedirectResponse("/users", status_code=303)
