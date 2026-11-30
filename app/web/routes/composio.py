"""Más apps: el catálogo de Composio como integraciones (cx_<app>)."""

from __future__ import annotations

from fastapi import APIRouter, Request

from ...core.errors import HubError
from ...core.tenancy import current_tenant
from ..i18n import N_
from ..deps import flash, hub, render, require_login

router = APIRouter()


@router.get("/composio")
async def composio_page(request: Request):
    require_login(request)
    h = hub(request)
    error = None
    if h.composio.enabled():
        try:
            await h.composio_catalog.refresh()
        except HubError as exc:
            error = f"{exc.message} {exc.details.get('body', '')}".strip()
    connected = {k for k in h.repo.connection_summary(current_tenant()) if k.startswith("cx_")}
    items = [{**t, "id": f"cx_{t['slug']}", "available": h.composio_catalog.available(t),
              "connected": f"cx_{t['slug']}" in connected} for t in h.composio_catalog.toolkits()]
    items.sort(key=lambda t: (not t["connected"], not t["available"], t["name"].lower()))
    if error:
        flash(request, "error", N_("Could not load the Composio catalog: {error}"), error=error)
    return render(request, "composio.html", active="composio", items=items, enabled=h.composio.enabled(),
                  available=sum(1 for i in items if i["available"]))
