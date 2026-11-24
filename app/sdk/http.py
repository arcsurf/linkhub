"""Helpers HTTP para acciones: un request con Bearer, manejo de errores y JSON en una línea."""

from __future__ import annotations

from typing import Any

from . import ActionContext, ActionError, raise_for_api


async def call(ctx: ActionContext, method: str, url: str, service: str, *, auth: bool = True,
               headers: dict[str, str] | None = None, **kwargs: Any) -> Any:
    """Hace el request con el access_token de la conexión y devuelve el JSON (o {} si no hay cuerpo)."""
    h = {**(ctx.bearer() if auth else {}), "Accept": "application/json", **(headers or {})}
    resp = await ctx.http.request(method, url, headers=h, **kwargs)
    raise_for_api(resp, service)
    if resp.status_code == 204 or not resp.content:
        return {}
    try:
        return resp.json()
    except ValueError:
        return {"raw": resp.text[:5000]}


def require(data: dict[str, Any], *fields: str) -> None:
    missing = [f for f in fields if data.get(f) in (None, "", [])]
    if missing:
        raise ActionError(f"Faltan campos: {', '.join(missing)}")


def pick(data: dict[str, Any], *fields: str) -> dict[str, Any]:
    return {k: data[k] for k in fields if data.get(k) is not None}
