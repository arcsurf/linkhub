"""Configuración: apps OAuth por proveedor (una vez por Google, Microsoft, LinkedIn…).

Se cargan desde el panel (cifradas en la base) o por variables de entorno, que tienen prioridad.
El client secret nunca se vuelve a mostrar: para cambiarlo se escribe uno nuevo.
"""

from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse, Response

from ...core.config import provider_env_names
from ...core.errors import HubError
from ..deps import flash, hub, render, require_csrf, require_login

router = APIRouter()


@router.get("/settings")
async def settings_page(request: Request):
    require_login(request)
    h = hub(request)
    providers = [{"p": p, "source": h.apps.source(p.id), "integrations": h.registry.integrations_of(p.id)}
                 for p in sorted(h.registry.providers.values(), key=lambda p: p.name.lower())]
    return render(request, "settings.html", active="settings", providers=[x for x in providers if x["integrations"]])


@router.get("/settings/providers/{provider_id}")
async def provider_page(request: Request, provider_id: str):
    require_login(request)
    h = hub(request)
    prov = h.registry.providers.get(provider_id)
    if not prov:
        return Response("No existe ese proveedor", status_code=404)
    stored = h.apps.fields(prov.id) or {}
    return render(request, "provider.html", active="settings", p=prov, source=h.apps.source(prov.id),
                  client_id=h.apps.client_id(prov.id), env_names=provider_env_names(prov.id),
                  values=h.apps.public_values(prov.id), has_value={f.name: bool(stored.get(f.name)) for f in prov.fields},
                  callback_url=h.callback_url(prov.id), integrations=h.registry.integrations_of(prov.id),
                  after=request.session.get("after_provider"), test=h.oauth.last_test(prov.id))


@router.post("/settings/providers/{provider_id}")
async def save_provider(request: Request, provider_id: str, csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    h = hub(request)
    prov = h.registry.providers.get(provider_id)
    if not prov:
        return Response("No existe ese proveedor", status_code=404)
    back = RedirectResponse(f"/settings/providers/{provider_id}", status_code=303)
    if h.apps.source(provider_id) == "env":
        flash(request, "error", "Este proveedor está definido por variables de entorno en el servidor")
        return back
    form = await request.form()
    current = h.apps.fields(provider_id) or {}
    # Los secretos vacíos conservan el valor guardado (nunca se vuelven a mostrar).
    client_id = str(form.get("client_id") or "").strip()
    secret = str(form.get("client_secret") or "").strip() or current.get("client_secret", "")
    extra: dict[str, str] = {}
    missing: list[str] = []
    for f in prov.fields:
        val = str(form.get(f"f_{f.name}") or "").strip() or (current.get(f.name, "") if f.secret else "")
        if val:
            extra[f.name] = val
        elif f.required:
            missing.append(f.label)
    if prov.kind != "app_key":
        if not client_id:
            missing.insert(0, prov.client_id_label)
        if prov.uses_client_secret and not secret:
            missing.insert(1, prov.client_secret_label)
    if missing:
        flash(request, "error", f"Faltan campos: {', '.join(missing)}")
        return back
    h.apps.save(provider_id, client_id, secret if prov.uses_client_secret else "", extra)
    done = "Ya podés usarla." if prov.kind == "app_key" else "Ya podés conectar cuentas."
    flash(request, "ok", f"{prov.name} guardado (cifrado). {done}")
    after = request.session.pop("after_provider", None)
    return RedirectResponse(after or f"/settings/providers/{provider_id}", status_code=303)


@router.post("/settings/providers/{provider_id}/delete")
async def delete_provider(request: Request, provider_id: str, csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    if hub(request).apps.delete(provider_id):
        flash(request, "ok", "Credenciales de la app borradas. Las cuentas ya conectadas siguen funcionando "
                              "hasta que haya que renovar su token.")
    return RedirectResponse("/settings", status_code=303)


@router.post("/settings/providers/{provider_id}/test")
async def test_provider(request: Request, provider_id: str, csrf_token: str = Form("")):
    """Prueba automática: credenciales (canje de un código inválido) y redirect URI (pantalla de autorización)."""
    require_csrf(request, csrf_token)
    h = hub(request)
    if provider_id not in h.registry.providers:
        return Response("No existe ese proveedor", status_code=404)
    res = await h.oauth.run_check(provider_id)
    msgs = {"ok": ("ok", "Prueba OK: la app OAuth responde bien"),
            "warn": ("error", "Prueba con advertencias: revisá el detalle"),
            "fail": ("error", "La prueba falló: revisá el detalle")}
    flash(request, *msgs[res["status"]])
    return RedirectResponse(f"/settings/providers/{provider_id}#test", status_code=303)


@router.post("/settings/providers/{provider_id}/test-login")
async def test_provider_login(request: Request, provider_id: str, csrf_token: str = Form("")):
    """Prueba completa: inicio de sesión con permisos mínimos; el token se descarta."""
    require_csrf(request, csrf_token)
    h = hub(request)
    try:
        return RedirectResponse(h.oauth.start_test_url(provider_id), status_code=303)
    except HubError as exc:
        flash(request, "error", exc.message)
        return RedirectResponse(f"/settings/providers/{provider_id}#test", status_code=303)
