"""PyPI (API JSON pública)."""

from __future__ import annotations

import re
from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.public import get_json

SERVICE = "PyPI"


async def get_package(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    name = str(data.get("name") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
        raise ActionError("name debe ser un nombre de paquete de PyPI")
    path = f"{name}/{data['version']}" if data.get("version") else name
    d = await get_json(ctx, f"https://pypi.org/pypi/{path}/json", SERVICE)
    info = d.get("info") or {}
    releases = sorted((d.get("releases") or {}).keys())
    return {"name": info.get("name"), "version": info.get("version"), "summary": info.get("summary"),
            "license": info.get("license_expression") or info.get("license"),
            "requires_python": info.get("requires_python"), "requires_dist": info.get("requires_dist") or [],
            "project_urls": info.get("project_urls") or {}, "author": info.get("author") or info.get("author_email"),
            "recent_versions": releases[-10:], "url": info.get("package_url")}
