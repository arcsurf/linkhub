"""Ingreso con usuario y contraseña, salida, recuperación de contraseña por email y registro (opcional)."""

from __future__ import annotations

import logging
import re

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from ...core.crypto import password_problem
from ...core.mailer import MailError
from ..deps import check_csrf, flash, hub, logged_in, render, settings, start_session

log = logging.getLogger("linkhub")
router = APIRouter()

MAX_FAILURES = 5          # por IP y por usuario
WINDOW = 300
RESET_PER_HOUR = 3        # correos de recuperación por cuenta y por hora
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,39}$")
GENERIC_RESET_MSG = ("Si el dato corresponde a una cuenta con email registrado, te mandamos un link para elegir "
                     "una contraseña nueva. Vence en 30 minutos.")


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
        flash(request, "error", "Demasiados intentos fallidos. Esperá 5 minutos.")
        return RedirectResponse("/login", status_code=303)
    user = repo.authenticate(username, password) if check_csrf(request, csrf_token) and username and password \
        else None
    if not user:
        repo.record_login_failure(ip, WINDOW)
        repo.record_login_failure(ukey, WINDOW)
        flash(request, "error", "Usuario o contraseña incorrectos")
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
        flash(request, "error", "La sesión del formulario venció; probá de nuevo")
        return RedirectResponse("/forgot", status_code=303)
    if not h.mailer.enabled:
        flash(request, "error", "La recuperación por email no está configurada. Pedile a un administrador que "
                                "te mande el link o te cambie la contraseña.")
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
        flash(request, "error", "El link venció o ya se usó. Pedí uno nuevo.")
        return RedirectResponse("/forgot", status_code=303)
    return render(request, "reset.html", token=token, username=user["username"])


@router.post("/reset/{token}")
async def reset(request: Request, token: str, password: str = Form(""), password2: str = Form(""),
                csrf_token: str = Form("")):
    h = hub(request)
    user = h.repo.peek_password_reset(token)
    if not user:
        flash(request, "error", "El link venció o ya se usó. Pedí uno nuevo.")
        return RedirectResponse("/forgot", status_code=303)
    problem = (None if check_csrf(request, csrf_token) else "La sesión del formulario venció; probá de nuevo") \
        or (None if password == password2 else "Las contraseñas no coinciden") \
        or password_problem(password, user["username"])
    if problem:
        flash(request, "error", problem)
        return RedirectResponse(f"/reset/{token}", status_code=303)
    user = h.repo.consume_password_reset(token, password)
    if not user:
        flash(request, "error", "El link venció o ya se usó. Pedí uno nuevo.")
        return RedirectResponse("/forgot", status_code=303)
    request.app.state.tenant_mw_invalidate()     # cierra las sesiones abiertas con la contraseña anterior
    await notify_password_changed(request, user)
    request.session.clear()
    flash(request, "ok", "Listo: ya podés ingresar con tu contraseña nueva.")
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
        return "El usuario tiene que tener de 3 a 40 caracteres: letras minúsculas, números, punto, guion o guion bajo"
    if repo.username_taken(username):
        return "Ese usuario ya existe"
    if not EMAIL_RE.match(email):
        return "El email no es válido"
    if password2 is not None and password != password2:
        return "Las contraseñas no coinciden"
    return password_problem(password, username)


@router.post("/signup")
async def signup(request: Request, organization: str = Form(""), username: str = Form(""), email: str = Form(""),
                 password: str = Form(""), password2: str = Form(""), csrf_token: str = Form("")):
    s, repo = settings(request), hub(request).repo
    if not s.allow_signup:
        return RedirectResponse("/login", status_code=303)
    ip = "signup-ip:" + _ip(request)
    problem = (None if check_csrf(request, csrf_token) else "La sesión del formulario venció; probá de nuevo") \
        or ("Demasiados registros desde tu red; probá más tarde" if repo.login_failures(ip, 3600) >= 5 else None) \
        or validate_new_user(repo, username, email, password, password2)
    if problem:
        flash(request, "error", problem)
        return RedirectResponse("/signup", status_code=303)
    repo.record_login_failure(ip, 3600)
    tenant_id = repo.create_tenant(organization or username)
    uid = repo.create_user(tenant_id, username, email, password)
    start_session(request, repo.get_user(uid))
    flash(request, "ok", "Cuenta creada. Tus credenciales se cifran con una clave propia de tu espacio.")
    return RedirectResponse("/", status_code=303)
