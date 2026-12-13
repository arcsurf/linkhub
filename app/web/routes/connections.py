"""Pantalla Conexiones, detalle de cada app, conexión OAuth / API key e íconos."""

from __future__ import annotations

import html

from fastapi import APIRouter, Form, Request
from fastapi.responses import FileResponse, RedirectResponse, Response

from ...core.errors import HubError
from ...core.tenancy import current_tenant
from ..i18n import N_
from ..deps import flash, hub, logged_in, render, require_csrf, require_login
from .service import with_params

router = APIRouter()


@router.get("/")
async def connections_page(request: Request):
    require_login(request)
    h = hub(request)
    sections = h.catalog.sections()
    connected = sum(1 for s in sections for c in s["items"] if c["count"])
    public = [i for i in h.catalog.public_items() if i["available"]]
    composio_more = sum(1 for t in h.composio_catalog.toolkits() if h.composio_catalog.available(t))
    return render(request, "connections.html", active="connections", sections=sections, connected=connected,
                  composio_more=composio_more,
                  total=sum(1 for i in h.registry.integrations.values() if i.auth_type != "none"), public=public)


@router.get("/integrations/{integration_id}")
async def integration_page(request: Request, integration_id: str):
    require_login(request)
    h = hub(request)
    try:
        integ = await h.resolve(integration_id)  # carga apps y acciones del catálogo de Composio si hace falta
    except HubError:
        return Response("No existe esa integración", status_code=404)
    prov = h.registry.provider_for(integ)
    tenant = current_tenant()
    return render(
        request, "integration.html", active="connections", integ=integ, provider=prov,
        state=h.connection_state(integ), connections=h.repo.list_connections(tenant, integ.id),
        provider_ready=bool((prov and prov.id in h.apps.configured()) or h.composio.uses_composio(integ)),
        via_composio=h.composio.uses_composio(integ),
        scopes=h.registry.scopes_for(integ) if prov else [],
        executions=h.repo.recent_executions(tenant, 10, integration=integ.id),
    )


@router.get("/connect/{integration_id}")
async def connect(request: Request, integration_id: str, next: str = ""):
    """Manda al usuario directo a iniciar sesión en el proveedor (Google, Microsoft, LinkedIn…)."""
    require_login(request)
    h = hub(request)
    try:
        integ = await h.resolve(integration_id)
    except HubError:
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
    if h.composio.uses_composio(integ):
        try:
            return RedirectResponse(await h.oauth.start_composio(integ), status_code=303)
        except HubError as exc:
            flash(request, "error", f"{exc.message} {exc.details.get('body', '')}".strip())
            return RedirectResponse(f"/integrations/{integ.id}", status_code=303)
    try:
        return RedirectResponse(h.oauth_start_url(integration_id), status_code=303)
    except HubError as exc:
        if exc.code == "needs_app_credentials" and integ.provider:
            # Primero configurar la app del proveedor; al guardar, vuelve a la app para conectarla.
            prov = h.registry.providers[integ.provider]
            flash(request, "error", N_("Before connecting {app}, set up the {provider} OAuth app (once for all its apps)."),
                  app=integ.name, provider=prov.name)
            request.session["after_provider"] = f"/integrations/{integ.id}"
            return RedirectResponse(f"/settings/providers/{prov.id}", status_code=303)
        flash(request, "error", exc.message)
        return RedirectResponse(f"/integrations/{integ.id}", status_code=303)


def _flash_connected(request: Request, res: dict, via_composio: bool = False) -> None:
    if res["account_label"]:
        flash(request, "ok", N_("Connected through Composio: {account}") if via_composio else N_("Connected: {account}"),
              account=res["account_label"])
    else:
        flash(request, "ok", N_("Connected through Composio: account #{id}") if via_composio
              else N_("Connected: account #{id}"), id=res["connection_id"])


@router.get("/oauth/callback/{provider_id}")
async def oauth_callback(request: Request, provider_id: str, code: str = "", state: str = "",
                         error: str = "", error_description: str = ""):
    h = hub(request)
    service = h.repo.peek_oauth_state(state) if state else None
    if service and service.get("return_to"):
        return await _service_callback(request, provider_id, service, code, state, error, error_description)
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
        flash(request, "error", N_("The sign-in test failed: {error}"), error=f"{error} {error_description}".strip())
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
        _flash_connected(request, res)
    except HubError as exc:
        flash(request, "error", f"{exc.message} {exc.details.get('body', '')}".strip())
    return RedirectResponse(back, status_code=303)


async def _service_callback(request: Request, provider_id: str, saved: dict, code: str, state: str,
                            error: str, error_description: str) -> RedirectResponse:
    """Conexión iniciada por la API de servicio: no usa la sesión del panel y vuelve a la app cliente."""
    h = hub(request)
    back = saved["return_to"]
    integration_id = saved["integration"]
    if error or not code:
        h.repo.pop_oauth_state(state)
        msg = f"Autorización cancelada o rechazada: {error} {error_description}".strip()
        h.oauth.record_event(integration_id, "provider_error", msg, tenant_id=saved["tenant_id"])
        return RedirectResponse(with_params(back, status="error", code=error or "cancelled", message=msg,
                                            integration_id=integration_id), status_code=303)
    try:
        res = await h.oauth_callback(provider_id, code.split("#")[0], state)
    except HubError as exc:
        return RedirectResponse(with_params(back, status="error", code=exc.code, message=exc.message,
                                            integration_id=integration_id), status_code=303)
    return RedirectResponse(with_params(back, status="connected", integration_id=res["integration_id"],
                                        connection_id=res["connection_id"], account_label=res["account_label"]),
                            status_code=303)


@router.get("/oauth/composio/callback")
async def composio_callback(request: Request, state: str = "", status: str = "", connected_account_id: str = ""):
    h = hub(request)
    service = h.repo.peek_oauth_state(state) if state else None
    if service and service.get("return_to"):
        back = service["return_to"]
        try:
            if h.composio.enabled():
                await h.composio_catalog.refresh()
            res = await h.oauth.composio_callback(state, status, connected_account_id)
        except HubError as exc:
            return RedirectResponse(with_params(back, status="error", code=exc.code, message=exc.message,
                                                integration_id=service["integration"]), status_code=303)
        return RedirectResponse(with_params(back, status="connected", integration_id=res["integration_id"],
                                            connection_id=res["connection_id"], account_label=res["account_label"]),
                                status_code=303)
    require_login(request)
    try:
        if h.composio.enabled():
            await h.composio_catalog.refresh()  # por si el servidor se reinició durante la conexión
        res = await h.oauth.composio_callback(state, status, connected_account_id)
    except HubError as exc:
        flash(request, "error", f"{exc.message} {exc.details.get('body', '')}".strip())
        return RedirectResponse("/", status_code=303)
    _flash_connected(request, res, via_composio=True)
    back = request.session.pop("after_connect", None) or f"/integrations/{res['integration_id']}"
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
    _flash_connected(request, res)
    back = request.session.pop("after_connect", None) or f"/integrations/{res['integration_id']}"
    return RedirectResponse(back, status_code=303)


@router.post("/connections/{connection_id}/delete")
async def delete_connection(request: Request, connection_id: int, integration_id: str = Form(...),
                            csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    h = hub(request)
    conn = h.repo.get_connection(current_tenant(), integration_id, connection_id)
    if conn and conn["credentials"].get("via") == "composio" and h.composio.enabled():
        await h.composio.delete_account(conn["credentials"]["connected_account_id"])
    if h.repo.delete_connection(current_tenant(), connection_id):
        flash(request, "ok", N_("Connection removed and credentials deleted"))
    return RedirectResponse(f"/integrations/{integration_id}", status_code=303)


@router.post("/connections/{connection_id}/default")
async def make_default(request: Request, connection_id: int, integration_id: str = Form(...),
                       csrf_token: str = Form("")):
    require_csrf(request, csrf_token)
    if hub(request).repo.set_default(current_tenant(), connection_id):
        flash(request, "ok", N_("Default account updated"))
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
    if app_id.startswith("cx_"):
        logo = await _composio_logo(request, app_id[3:])
        if logo:
            return Response(logo[0], media_type=logo[1], headers=headers)
    integ = h.registry.get(app_id)
    if integ is None and app_id.startswith("cx_"):
        t = h.composio_catalog.toolkit(app_id[3:])
        integ_name = t["name"] if t else app_id[3:]
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" '
               f'fill="#6D28D9"/><text x="16" y="21" font-family="system-ui,sans-serif" font-size="13" '
               f'font-weight="700" fill="#fff" text-anchor="middle">{html.escape(_initials(integ_name))}</text></svg>')
        return Response(svg, media_type="image/svg+xml", headers=headers)
    planned = next((p for p in h.registry.planned if p.id == app_id), None)
    name, color = (integ.name, integ.color) if integ else (planned.name, planned.color) if planned else ("?", "#64748b")
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" '
           f'fill="{html.escape(color)}"/><text x="16" y="21" font-family="system-ui,sans-serif" font-size="13" '
           f'font-weight="700" fill="#fff" text-anchor="middle">{html.escape(_initials(name))}</text></svg>')
    return Response(svg, media_type="image/svg+xml", headers=headers)


_LOGOS: dict[str, tuple[bytes, str] | None] = {}


async def _composio_logo(request: Request, slug: str) -> tuple[bytes, str] | None:
    """Logo de una app de Composio, descargado una vez (con protección SSRF) y servido desde LinkHub."""
    if slug in _LOGOS:
        return _LOGOS[slug]
    h = hub(request)
    t = h.composio_catalog.toolkit(slug)
    result = None
    if t and str(t.get("logo") or "").startswith("https://"):
        from ...sdk import ActionContext, ActionError
        from ...sdk.public import fetch_public_url
        try:
            resp = await fetch_public_url(ActionContext(h.http, {}, lambda c: None), t["logo"], max_bytes=300_000,
                                          accept="image/*")
            ctype = resp.headers.get("content-type", "").split(";")[0]
            if ctype.startswith("image/") and ctype != "image/svg+xml":  # SVG externo: no (puede traer scripts)
                result = (resp.content, ctype)
        except (ActionError, Exception):  # noqa: BLE001 - un logo que falla no rompe la página
            result = None
    if len(_LOGOS) > 2000:
        _LOGOS.clear()
    _LOGOS[slug] = result
    return result
