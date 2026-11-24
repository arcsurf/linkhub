"""Datos públicos: conectores que no requieren conectar ninguna cuenta (auth_type="none")."""

from __future__ import annotations

from fastapi import APIRouter, Request

from ..deps import hub, render, require_login

router = APIRouter()


@router.get("/public")
async def public_page(request: Request):
    require_login(request)
    items = hub(request).catalog.public_items()
    return render(request, "public.html", active="public", items=items,
                  available=sum(1 for i in items if i["available"]))
