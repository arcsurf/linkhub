"""Configuración: apps OAuth por proveedor (una vez por Google, Microsoft, LinkedIn…).

Se cargan desde el panel (cifradas en la base) o por variables de entorno, que tienen prioridad.
El client secret nunca se vuelve a mostrar: para cambiarlo se escribe uno nuevo.
"""

from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse, Response

from ...core.config import provider_env_names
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
    return render(request, "provider.html", active="settings", p=prov, source=h.apps.source(prov.id),
                  client_id=h.apps.client_id(prov.id), env_names=provider_env_names(prov.id),
                  callback_url=h.callback_url(prov.id), integrations=h.registry.integrations_of(prov.id),
                  after=request.session.get("after_provider"))


@router.post("/settings/providers/{provider_id}")
async def save_provider(request: Request, provider_id: str, client_id: str = Form(""),
                        client_secret: str = Form(""), csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    h = hub(request)
    if provider_id not in h.registry.providers:
        return Response("No existe ese proveedor", status_code=404)
    if h.apps.source(provider_id) == "env":
        flash(request, "error", "Este proveedor está definido por variables de entorno en el servidor")
        return RedirectResponse(f"/settings/providers/{provider_id}", status_code=303)
    current = h.apps.get(provider_id)
    secret = client_secret.strip() or (current[1] if current else "")
    if not client_id.strip() or not secret:
        flash(request, "error", "Client ID y Client secret son obligatorios")
        return RedirectResponse(f"/settings/providers/{provider_id}", status_code=303)
    h.apps.save(provider_id, client_id.strip(), secret)
    flash(request, "ok", f"App de {h.registry.providers[provider_id].name} guardada (cifrada). Ya podés conectar cuentas.")
    after = request.session.pop("after_provider", None)
    return RedirectResponse(after or f"/settings/providers/{provider_id}", status_code=303)


@router.post("/settings/providers/{provider_id}/delete")
async def delete_provider(request: Request, provider_id: str, csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    if hub(request).apps.delete(provider_id):
        flash(request, "ok", "Credenciales de la app borradas. Las cuentas ya conectadas siguen funcionando "
                              "hasta que haya que renovar su token.")
    return RedirectResponse("/settings", status_code=303)
