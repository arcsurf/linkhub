"""Pantalla Conexiones, detalle de cada app, conexión OAuth / API key e íconos."""

from __future__ import annotations

import html

from fastapi import APIRouter, Form, Request
from fastapi.responses import FileResponse, RedirectResponse, Response

from ...core.errors import HubError
from ...core.tenancy import current_tenant
from ..deps import flash, hub, logged_in, render, require_csrf, require_login

router = APIRouter()


@router.get("/")
async def connections_page(request: Request):
    require_login(request)
    h = hub(request)
    sections = h.catalog.sections()
    connected = sum(1 for s in sections for c in s["items"] if c["count"])
    public = [i for i in h.catalog.public_items() if i["available"]]
    return render(request, "connections.html", active="connections", sections=sections, connected=connected,
                  total=sum(1 for i in h.registry.integrations.values() if i.auth_type != "none"), public=public)


@router.get("/integrations/{integration_id}")
async def integration_page(request: Request, integration_id: str):
    require_login(request)
    h = hub(request)
    integ = h.registry.get(integration_id)
    if not integ:
        return Response("No existe esa integración", status_code=404)
    prov = h.registry.provider_for(integ)
    tenant = current_tenant()
    return render(
        request, "integration.html", active="connections", integ=integ, provider=prov,
        state=h.connection_state(integ), connections=h.repo.list_connections(tenant, integ.id),
        provider_ready=bool(prov and prov.id in h.apps.configured()),
        scopes=h.registry.scopes_for(integ) if prov else [],
        executions=h.repo.recent_executions(tenant, 10, integration=integ.id),
    )


@router.get("/connect/{integration_id}")
async def connect(request: Request, integration_id: str, next: str = ""):
    """Manda al usuario directo a iniciar sesión en el proveedor (Google, Microsoft, LinkedIn…)."""
    require_login(request)
    h = hub(request)
    integ = h.registry.get(integration_id)
    if not integ:
        return Response("No existe esa integración", status_code=404)
    if next.startswith("/") and not next.startswith("//"):
        request.session["after_connect"] = next
    if integ.auth_type == "none":
        return RedirectResponse(f"/integrations/{integ.id}", status_code=303)
    if integ.auth_type == "app":
        if integ.provider in h.apps.configured():
            return RedirectResponse(f"/integrations/{integ.id}", status_code=303)
        request.session["after_provider"] = f"/integrations/{integ.id}"
        return RedirectResponse(f"/settings/providers/{integ.provider}", status_code=303)
    try:
        return RedirectResponse(h.oauth_start_url(integration_id), status_code=303)
    except HubError as exc:
        if exc.code == "needs_app_credentials" and integ.provider:
            # Primero configurar la app del proveedor; al guardar, vuelve a la app para conectarla.
            prov = h.registry.providers[integ.provider]
            flash(request, "error", f"Antes de conectar {integ.name}, configurá la app OAuth de {prov.name} "
                                    "(una sola vez para todas sus apps).")
            request.session["after_provider"] = f"/integrations/{integ.id}"
            return RedirectResponse(f"/settings/providers/{prov.id}", status_code=303)
        flash(request, "error", exc.message)
        return RedirectResponse(f"/integrations/{integ.id}", status_code=303)


@router.get("/oauth/callback/{provider_id}")
async def oauth_callback(request: Request, provider_id: str, code: str = "", state: str = "",
                         error: str = "", error_description: str = ""):
    h = hub(request)
    if not logged_in(request):
        saved = h.repo.peek_oauth_state(state) if state else None
        h.oauth.record_event((saved or {}).get("integration") or provider_id, "callback_without_session",
                             "Volvió de la autorización sin sesión del panel (cookie no enviada o vencida); "
                             "se pidió login y se reintentará el callback", tenant_id=(saved or {}).get("tenant_id"))
    require_login(request)
    back = "/"
    prov = h.registry.providers.get(provider_id)
    if prov and prov.kind == "token_fragment" and not code and not error:
        # Trello devuelve el token en el fragmento (#token=…): una página mínima lo lee y lo envía por POST.
        return render(request, "fragment.html", provider_id=prov.id, provider_name=prov.name, state=state)
    peek = h.repo.peek_oauth_state(state) if state else None
    if peek and peek["integration"].startswith("__test__:") and (error or not code):
        h.repo.pop_oauth_state(state)
        h.oauth.record_test(provider_id, h.oauth.login_test_result(
            provider_id, "fail", f"El proveedor devolvió un error al autorizar: {error} {error_description}".strip()),
            tenant_id=peek["tenant_id"])
        flash(request, "error", f"La prueba de inicio de sesión falló: {error} {error_description}".strip())
        return RedirectResponse(f"/settings/providers/{provider_id}#test", status_code=303)
    if error or not code:
        saved = h.repo.pop_oauth_state(state) if state else None
        integ = h.registry.get(saved["integration"]) if saved else None
        if integ:
            back = f"/integrations/{integ.id}"
        name = integ.name if integ else provider_id
        msg = f"Autorización cancelada o rechazada por {name}: {error} {error_description}".strip()
        if error in ("invalid_scope_error", "invalid_scope"):
            msg += h.oauth.scope_hint(integ)
        h.oauth.record_event(integ.id if integ else provider_id, "provider_error", msg,
                             tenant_id=saved["tenant_id"] if saved else None)
        request.session.pop("after_connect", None)
        flash(request, "error", msg)
        return RedirectResponse(back, status_code=303)
    try:
        res = await h.oauth_callback(provider_id, code.split("#")[0], state)
        if res.get("test"):
            flash(request, "ok" if res["status"] == "ok" else "error", res["detail"])
            return RedirectResponse(f"/settings/providers/{provider_id}#test", status_code=303)
        back = request.session.pop("after_connect", None) or f"/integrations/{res['integration_id']}"
        flash(request, "ok", f"Conectado: {res['account_label'] or 'cuenta #' + str(res['connection_id'])}")
    except HubError as exc:
        flash(request, "error", f"{exc.message} {exc.details.get('body', '')}".strip())
    return RedirectResponse(back, status_code=303)


@router.post("/oauth/fragment/{provider_id}")
async def oauth_fragment(request: Request, provider_id: str, state: str = Form(""), token: str = Form(""),
                         error: str = Form(""), csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    h = hub(request)
    peek = h.repo.peek_oauth_state(state) if state else None
    is_test = bool(peek and peek["integration"].startswith("__test__:"))
    if error or not token:
        if state:
            h.repo.pop_oauth_state(state)
        msg = f"La autorización no devolvió un token ({error or 'cancelada'})"
        if is_test:
            h.oauth.record_test(provider_id, h.oauth.login_test_result(provider_id, "fail", msg),
                                tenant_id=peek["tenant_id"])
        flash(request, "error", msg)
        dest = f"/settings/providers/{provider_id}#test" if is_test else (
            f"/integrations/{peek['integration']}" if peek else "/")
        return RedirectResponse(dest, status_code=303)
    try:
        res = await h.oauth.fragment_callback(provider_id, state, token)
    except HubError as exc:
        flash(request, "error", exc.message)
        return RedirectResponse("/", status_code=303)
    if res.get("test"):
        flash(request, "ok" if res["status"] == "ok" else "error", res["detail"])
        return RedirectResponse(f"/settings/providers/{provider_id}#test", status_code=303)
    flash(request, "ok", f"Conectado: {res['account_label'] or 'cuenta #' + str(res['connection_id'])}")
    back = request.session.pop("after_connect", None) or f"/integrations/{res['integration_id']}"
    return RedirectResponse(back, status_code=303)


@router.post("/connections/{connection_id}/delete")
async def delete_connection(request: Request, connection_id: int, integration_id: str = Form(...),
                            csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    if hub(request).repo.delete_connection(current_tenant(), connection_id):
        flash(request, "ok", "Conexión eliminada y credenciales borradas")
    return RedirectResponse(f"/integrations/{integration_id}", status_code=303)


@router.post("/connections/{connection_id}/default")
async def make_default(request: Request, connection_id: int, integration_id: str = Form(...),
                       csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    if hub(request).repo.set_default(current_tenant(), connection_id):
        flash(request, "ok", "Cuenta predeterminada actualizada")
    return RedirectResponse(f"/integrations/{integration_id}", status_code=303)


def _initials(name: str) -> str:
    words = [w for w in name.replace("(", " ").replace(")", " ").split() if w[0].isalnum()]
    if not words:
        return "?"
    return (words[0][0] + (words[1][0] if len(words) > 1 else "")).upper()


@router.get("/icons/{app_id}.svg")
async def icon(request: Request, app_id: str):
    h = hub(request)
    path = h.registry.icons.get(app_id)
    headers = {"Cache-Control": "public, max-age=86400"}
    if path:
        return FileResponse(path, media_type="image/svg+xml", headers=headers)
    integ = h.registry.get(app_id)
    planned = next((p for p in h.registry.planned if p.id == app_id), None)
    name, color = (integ.name, integ.color) if integ else (planned.name, planned.color) if planned else ("?", "#64748b")
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" '
           f'fill="{html.escape(color)}"/><text x="16" y="21" font-family="system-ui,sans-serif" font-size="13" '
           f'font-weight="700" fill="#fff" text-anchor="middle">{html.escape(_initials(name))}</text></svg>')
    return Response(svg, media_type="image/svg+xml", headers=headers)
