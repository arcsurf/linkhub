"""Registros: historial de ejecuciones con filtros."""

from __future__ import annotations

import json
import time

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse, Response

from ...core.tenancy import current_tenant
from ..deps import hub, render, require_login

router = APIRouter()


@router.get("/logs")
async def logs_page(request: Request, integration: str = "", status: str = ""):
    require_login(request)
    h = hub(request)
    tenant = current_tenant()
    rows = h.repo.recent_executions(tenant, 200, integration=integration or None, status=status or None)
    names = {i.id: i.name for i in h.registry.integrations.values()}
    stats = h.repo.execution_stats(tenant, time.time() - 7 * 86400)
    return render(request, "logs.html", active="logs", executions=rows, names=names, integration=integration,
                  status=status, stats=stats)


@router.get("/logs/{execution_id}")
async def log_detail(request: Request, execution_id: str):
    require_login(request)
    h = hub(request)
    ex = h.repo.get_execution(current_tenant(), execution_id)
    if not ex:
        return Response("No existe esa ejecución", status_code=404)
    return render(request, "log_detail.html", active="logs", ex=ex,
                  name=(h.registry.get(ex["integration_id"]).name if h.registry.get(ex["integration_id"])
                        else ex["integration_id"]),
                  input_json=json.dumps(ex["input"], ensure_ascii=False, indent=2),
                  output_json=json.dumps(ex["output"], ensure_ascii=False, indent=2))


@router.get("/executions")
async def legacy_executions():
    return RedirectResponse("/logs", status_code=308)
