"""Configuración: apps OAuth por proveedor (una vez por Google, Microsoft, LinkedIn…).

Se cargan desde el panel (cifradas en la base) o por variables de entorno, que tienen prioridad.
El client secret nunca se vuelve a mostrar: para cambiarlo se escribe uno nuevo.
"""

from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse, Response

from ...core.config import provider_env_names
from ...core.errors import HubError
from ..i18n import N_
from ..deps import flash, hub, render, require_admin, require_csrf, require_login

router = APIRouter()


@router.get("/settings")
async def settings_page(request: Request):
    require_login(request)
    h = hub(request)
    providers = [{"p": p, "source": h.apps.source(p.id), "integrations": h.registry.integrations_of(p.id)}
                 for p in sorted(h.registry.providers.values(), key=lambda p: p.name.lower())]
    providers = [dict(x, composio=h.composio.mode(x["p"].id) == "composio") for x in providers if x["integrations"]]
    return render(request, "settings.html", active="settings", providers=providers,
                  composio_enabled=h.composio.enabled(), composio_source=h.apps.source("composio"))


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
                  after=request.session.get("after_provider"), test=h.oauth.last_test(prov.id),
                  composio_supported=h.composio.supports(prov.id) and prov.id != "composio",
                  composio_enabled=h.composio.enabled(), mode=h.composio.mode(prov.id),
                  composio_apps=[i for i in h.registry.integrations_of(prov.id) if i.composio_toolkit],
                  own_only_apps=[i for i in h.registry.integrations_of(prov.id) if not i.composio_toolkit])


@router.post("/settings/providers/{provider_id}")
async def save_provider(request: Request, provider_id: str, csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    require_admin(request)  # la configuración es de toda la plataforma
    h = hub(request)
    prov = h.registry.providers.get(provider_id)
    if not prov:
        return Response("No existe ese proveedor", status_code=404)
    back = RedirectResponse(f"/settings/providers/{provider_id}", status_code=303)
    if h.apps.source(provider_id) == "env":
        flash(request, "error", N_("This provider is defined by environment variables on the server"))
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
        flash(request, "error", N_("Missing fields: {fields}"), fields=", ".join(missing))
        return back
    h.apps.save(provider_id, client_id, secret if prov.uses_client_secret else "", extra)
    flash(request, "ok", N_("{provider} saved (encrypted). You can use it now.") if prov.kind == "app_key"
          else N_("{provider} saved (encrypted). You can connect accounts now."), provider=prov.name)
    after = request.session.pop("after_provider", None)
    return RedirectResponse(after or f"/settings/providers/{provider_id}", status_code=303)


@router.post("/settings/providers/{provider_id}/delete")
async def delete_provider(request: Request, provider_id: str, csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    require_admin(request)  # la configuración es de toda la plataforma
    if hub(request).apps.delete(provider_id):
        flash(request, "ok", N_("App credentials deleted. Already-connected accounts keep working until their token has to be renewed."))
    return RedirectResponse("/settings", status_code=303)


@router.post("/settings/providers/{provider_id}/test")
async def test_provider(request: Request, provider_id: str, csrf_token: str = Form("")):
    """Prueba automática: credenciales (canje de un código inválido) y redirect URI (pantalla de autorización)."""
    require_csrf(request, csrf_token)
    require_admin(request)  # la configuración es de toda la plataforma
    h = hub(request)
    if provider_id not in h.registry.providers:
        return Response("No existe ese proveedor", status_code=404)
    res = await h.oauth.run_check(provider_id)
    msgs = {"ok": ("ok", N_("Test OK: the OAuth app responds correctly")),
            "warn": ("error", N_("Test with warnings: check the details")),
            "fail": ("error", N_("The test failed: check the details"))}
    flash(request, *msgs[res["status"]])
    return RedirectResponse(f"/settings/providers/{provider_id}#test", status_code=303)


@router.post("/settings/providers/{provider_id}/test-login")
async def test_provider_login(request: Request, provider_id: str, csrf_token: str = Form("")):
    """Prueba completa: inicio de sesión con permisos mínimos; el token se descarta."""
    require_csrf(request, csrf_token)
    require_admin(request)  # la configuración es de toda la plataforma
    h = hub(request)
    try:
        return RedirectResponse(h.oauth.start_test_url(provider_id), status_code=303)
    except HubError as exc:
        flash(request, "error", exc.message)
        return RedirectResponse(f"/settings/providers/{provider_id}#test", status_code=303)


@router.post("/settings/providers/{provider_id}/mode")
async def set_mode(request: Request, provider_id: str, mode: str = Form("own"), csrf_token: str = Form("")):
    """Modo de conexión del proveedor: app propia u OAuth gestionado por Composio."""
    require_csrf(request, csrf_token)
    require_admin(request)
    h = hub(request)
    prov = h.registry.providers.get(provider_id)
    if not prov or not h.composio.supports(provider_id):
        return Response("Ese proveedor no admite Composio", status_code=404)
    if mode == "composio" and not h.composio.enabled():
        flash(request, "error", N_("First set up the Composio API key (Settings → Composio)"))
        return RedirectResponse("/settings/providers/composio", status_code=303)
    h.composio.set_mode(provider_id, mode)
    flash(request, "ok", N_("{provider}: new accounts connect through Composio") if mode == "composio"
          else N_("{provider}: new accounts connect with your own app"), provider=prov.name)
    return RedirectResponse(f"/settings/providers/{provider_id}", status_code=303)
