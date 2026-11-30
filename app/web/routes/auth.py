"""Ingreso con usuario y contraseña, salida, recuperación de contraseña por email y registro (opcional)."""

from __future__ import annotations

import logging
import re

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from ...core.crypto import password_problem
from ...core.mailer import MailError
from ..deps import check_csrf, flash, hub, logged_in, render, settings, start_session
from ..i18n import COOKIE, N_, normalize

log = logging.getLogger("linkhub")
router = APIRouter()

MAX_FAILURES = 5          # por IP y por usuario
WINDOW = 300
RESET_PER_HOUR = 3        # correos de recuperación por cuenta y por hora
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,39}$")
GENERIC_RESET_MSG = N_("If that matches an account with a registered email, we sent you a link to choose a new password. It expires in 30 minutes.")


def _ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def _safe_next(nxt: str) -> str:
    return nxt if nxt.startswith("/") and not nxt.startswith("//") else "/"


@router.get("/login")
async def login_form(request: Request):
    if logged_in(request):
        return RedirectResponse("/", status_code=303)
    return render(request, "login.html")


@router.post("/login")
async def login(request: Request, username: str = Form(""), password: str = Form(""), csrf_token: str = Form("")):
    repo = hub(request).repo
    ip, ukey = "ip:" + _ip(request), "user:" + username.strip().lower()[:58]
    if repo.login_failures(ip, WINDOW) >= MAX_FAILURES or repo.login_failures(ukey, WINDOW) >= MAX_FAILURES:
        flash(request, "error", N_("Too many failed attempts. Wait 5 minutes."))
        return RedirectResponse("/login", status_code=303)
    user = repo.authenticate(username, password) if check_csrf(request, csrf_token) and username and password \
        else None
    if not user:
        repo.record_login_failure(ip, WINDOW)
        repo.record_login_failure(ukey, WINDOW)
        flash(request, "error", N_("Incorrect username or password"))
        return RedirectResponse("/login", status_code=303)
    repo.clear_login_failures(ip)
    repo.clear_login_failures(ukey)
    nxt = _safe_next(request.session.get("next", "/"))
    start_session(request, user)
    log.info("Ingreso: usuario %s (tenant %s)", user["username"], user["tenant_id"])
    return RedirectResponse(nxt, status_code=303)


@router.post("/logout")
async def logout(request: Request, csrf_token: str = Form("")):
    if check_csrf(request, csrf_token):
        request.session.clear()
    return RedirectResponse("/login", status_code=303)


# ---------------------------------------------------------------------- recuperación de contraseña
@router.get("/forgot")
async def forgot_form(request: Request):
    return render(request, "forgot.html")


async def send_reset_email(request: Request, user: dict, *, by_admin: bool = False) -> None:
    h = hub(request)
    token = h.repo.create_password_reset(user["id"])
    link = f"{h.settings.base_url}/reset/{token}"
    intro = ("Un administrador de LinkHub pidió que elijas una contraseña nueva" if by_admin
             else "Alguien (seguramente vos) pidió recuperar la contraseña")
    await h.mailer.send(user["email"], "LinkHub: elegí una contraseña nueva", (
        f"Hola {user['username']},\n\n{intro} de tu cuenta de LinkHub ({h.settings.base_url}).\n\n"
        f"Entrá a este link para elegirla (vence en 30 minutos y sirve una sola vez):\n{link}\n\n"
        "Si no lo pediste, ignorá este correo: tu contraseña actual sigue funcionando.\n"))


@router.post("/forgot")
async def forgot(request: Request, login: str = Form(""), csrf_token: str = Form("")):
    h = hub(request)
    ip = "reset-ip:" + _ip(request)
    if not check_csrf(request, csrf_token):
        flash(request, "error", N_("The form session expired; please try again"))
        return RedirectResponse("/forgot", status_code=303)
    if not h.mailer.enabled:
        flash(request, "error", N_("Email recovery is not configured. Ask an administrator to send you the link or change your password."))
        return RedirectResponse("/forgot", status_code=303)
    if h.repo.login_failures(ip, 3600) >= 10:
        flash(request, "ok", GENERIC_RESET_MSG)
        return RedirectResponse("/login", status_code=303)
    h.repo.record_login_failure(ip, 3600)
    login = login.strip().lower()
    targets = h.repo.users_by_email(login) if "@" in login else [u for u in [h.repo.find_user(login)] if u]
    for user in targets:
        if not user["email"] or user["disabled_at"] or user["tenant_disabled_at"]:
            continue
        if h.repo.recent_resets(user["id"], 3600) >= RESET_PER_HOUR:
            continue
        try:
            await send_reset_email(request, user)
        except MailError as exc:
            log.error("No se pudo mandar el correo de recuperación: %s", exc)
    # Misma respuesta exista o no la cuenta: no revela qué usuarios o emails están registrados.
    flash(request, "ok", GENERIC_RESET_MSG)
    return RedirectResponse("/login", status_code=303)


@router.get("/reset/{token}")
async def reset_form(request: Request, token: str):
    user = hub(request).repo.peek_password_reset(token)
    if not user:
        flash(request, "error", N_("The link expired or was already used. Request a new one."))
        return RedirectResponse("/forgot", status_code=303)
    return render(request, "reset.html", token=token, username=user["username"])


@router.post("/reset/{token}")
async def reset(request: Request, token: str, password: str = Form(""), password2: str = Form(""),
                csrf_token: str = Form("")):
    h = hub(request)
    user = h.repo.peek_password_reset(token)
    if not user:
        flash(request, "error", N_("The link expired or was already used. Request a new one."))
        return RedirectResponse("/forgot", status_code=303)
    problem = (None if check_csrf(request, csrf_token) else N_("The form session expired; please try again")) \
        or (None if password == password2 else N_("Passwords do not match")) \
        or password_problem(password, user["username"])
    if problem:
        flash(request, "error", problem)
        return RedirectResponse(f"/reset/{token}", status_code=303)
    user = h.repo.consume_password_reset(token, password)
    if not user:
        flash(request, "error", N_("The link expired or was already used. Request a new one."))
        return RedirectResponse("/forgot", status_code=303)
    request.app.state.tenant_mw_invalidate()     # cierra las sesiones abiertas con la contraseña anterior
    await notify_password_changed(request, user)
    request.session.clear()
    flash(request, "ok", N_("Done: you can now sign in with your new password."))
    return RedirectResponse("/login", status_code=303)


async def notify_password_changed(request: Request, user: dict) -> None:
    h = hub(request)
    if not (h.mailer.enabled and user.get("email")):
        return
    try:
        await h.mailer.send(user["email"], "LinkHub: tu contraseña cambió", (
            f"Hola {user['username']},\n\nLa contraseña de tu cuenta de LinkHub ({h.settings.base_url}) acaba de "
            "cambiar y se cerraron las sesiones abiertas.\n\nSi no fuiste vos, pedí una recuperación de contraseña "
            "ya mismo y avisale a un administrador.\n"))
    except MailError as exc:
        log.error("No se pudo mandar el aviso de cambio de contraseña: %s", exc)


# ---------------------------------------------------------------------- registro abierto (LINKHUB_ALLOW_SIGNUP)
@router.get("/signup")
async def signup_form(request: Request):
    if not settings(request).allow_signup:
        return RedirectResponse("/login", status_code=303)
    return render(request, "signup.html")


def validate_new_user(repo, username: str, email: str, password: str, password2: str | None = None) -> str | None:
    username, email = username.strip().lower(), email.strip().lower()
    if not USERNAME_RE.match(username):
        return N_("The username must be 3 to 40 characters: lowercase letters, numbers, dot, hyphen or underscore")
    if repo.username_taken(username):
        return N_("That username already exists")
    if not EMAIL_RE.match(email):
        return N_("The email is not valid")
    if password2 is not None and password != password2:
        return N_("Passwords do not match")
    return password_problem(password, username)


@router.post("/signup")
async def signup(request: Request, organization: str = Form(""), username: str = Form(""), email: str = Form(""),
                 password: str = Form(""), password2: str = Form(""), csrf_token: str = Form("")):
    s, repo = settings(request), hub(request).repo
    if not s.allow_signup:
        return RedirectResponse("/login", status_code=303)
    ip = "signup-ip:" + _ip(request)
    problem = (None if check_csrf(request, csrf_token) else N_("The form session expired; please try again")) \
        or (N_("Too many sign-ups from your network; try again later") if repo.login_failures(ip, 3600) >= 5 else None) \
        or validate_new_user(repo, username, email, password, password2)
    if problem:
        flash(request, "error", problem)
        return RedirectResponse("/signup", status_code=303)
    repo.record_login_failure(ip, 3600)
    tenant_id = repo.create_tenant(organization or username)
    uid = repo.create_user(tenant_id, username, email, password)
    start_session(request, repo.get_user(uid))
    flash(request, "ok", N_("Account created. Your credentials are encrypted with your space's own key."))
    return RedirectResponse("/", status_code=303)


# ---------------------------------------------------------------------- idioma del panel
@router.get("/lang")
async def set_language(request: Request, code: str = "", next: str = "/"):
    """Guarda el idioma en una cookie (vale también antes de ingresar) y vuelve a la página."""
    resp = RedirectResponse(_safe_next(next), status_code=303)
    lang = normalize(code)
    if lang:
        resp.set_cookie(COOKIE, lang, max_age=365 * 86400, samesite="lax", httponly=True,
                        secure=settings(request).https)
    return resp
