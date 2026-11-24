"""Instalar: cómo conectar Hermes / Claude Code y gestión de API keys del tenant."""

from __future__ import annotations

from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse

from ...core.crypto import new_api_key
from ...core.tenancy import current_tenant
from ..deps import flash, hub, render, require_csrf, require_login

router = APIRouter()


@router.get("/install")
async def install_page(request: Request):
    require_login(request)
    h = hub(request)
    new_key = request.session.pop("new_api_key", None)
    return render(request, "install.html", active="install", mcp_url=f"{h.settings.base_url}/mcp",
                  keys=h.repo.list_api_keys(current_tenant()), new_key=new_key)


@router.post("/install/keys")
async def create_key(request: Request, name: str = Form(""), csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    key = new_api_key()
    hub(request).repo.add_api_key(current_tenant(), (name.strip() or "Nueva clave")[:200], key)
    # Se muestra UNA vez; en la base solo queda el hash.
    request.session["new_api_key"] = key
    return RedirectResponse("/install#keys", status_code=303)


@router.post("/install/keys/{key_id}/revoke")
async def revoke_key(request: Request, key_id: int, csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    if hub(request).repo.revoke_api_key(current_tenant(), key_id):
        request.app.state.tenant_mw_invalidate()
        flash(request, "ok", "API key revocada. Los clientes que la usaban dejan de tener acceso.")
    return RedirectResponse("/install#keys", status_code=303)
