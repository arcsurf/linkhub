"""npm registry (público)."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import quote

from app.sdk import ActionContext, ActionError
from app.sdk.http import require
from app.sdk.public import get_json
from app.sdk.schema import clamp

REGISTRY = "https://registry.npmjs.org"
SERVICE = "npm"


def _name(data: dict[str, Any]) -> str:
    name = str(data.get("name") or "").strip()
    if not re.fullmatch(r"(@[a-z0-9][\w.-]*/)?[a-z0-9][\w.-]*", name, re.I):
        raise ActionError("name debe ser un nombre de paquete npm (p. ej. react o @types/node)")
    return name


async def search_packages(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "query")
    res = await get_json(ctx, f"{REGISTRY}/-/v1/search", SERVICE,
                         params={"text": data["query"], "size": clamp(data.get("limit"), 10, 1, 50)})
    return {"packages": [{"name": o["package"]["name"], "version": o["package"].get("version"),
                          "description": o["package"].get("description"),
                          "url": (o["package"].get("links") or {}).get("npm")} for o in res.get("objects", [])]}


async def get_package(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    name = _name(data)
    enc = quote(name, safe="@")
    pkg = await get_json(ctx, f"{REGISTRY}/{enc}/{data.get('version') or 'latest'}", SERVICE)
    try:
        dl = await get_json(ctx, f"https://api.npmjs.org/downloads/point/last-week/{enc}", SERVICE, ttl=3600)
    except ActionError:
        dl = {}
    repo = pkg.get("repository")
    return {"name": pkg.get("name"), "version": pkg.get("version"), "description": pkg.get("description"),
            "license": pkg.get("license"), "homepage": pkg.get("homepage"),
            "repository": repo.get("url") if isinstance(repo, dict) else repo,
            "dependencies": pkg.get("dependencies", {}), "engines": pkg.get("engines"),
            "weekly_downloads": dl.get("downloads"), "url": f"https://www.npmjs.com/package/{name}"}
