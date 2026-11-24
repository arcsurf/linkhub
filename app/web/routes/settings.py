"""Configuración: estado de las apps OAuth de la plataforma (solo lectura).

Las credenciales de las apps (client_id / client_secret) NO se cargan desde el panel: las define quien opera LinkHub
con variables de entorno (LINKHUB_<PROVEEDOR>_CLIENT_ID / _CLIENT_SECRET) o con el gestor de secretos de la nube.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import Response

from ...core.config import provider_env_names
from ..deps import hub, render, require_login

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
                  env_names=provider_env_names(prov.id), callback_url=h.callback_url(prov.id),
                  integrations=h.registry.integrations_of(prov.id))
