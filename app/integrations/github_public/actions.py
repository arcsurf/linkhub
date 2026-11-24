"""GitHub público (API REST sin autenticar: 60 pedidos por hora por IP)."""

from __future__ import annotations

from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import require
from app.sdk.public import get_json, get_text
from app.sdk.schema import clamp

API = "https://api.github.com"
SERVICE = "GitHub"
HEADERS = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}


def _repo(data: dict[str, Any]) -> str:
    repo = str(data.get("repo") or "").strip().removeprefix("https://github.com/").strip("/")
    if repo.count("/") != 1:
        raise ActionError("repo debe tener el formato dueño/nombre")
    return repo


def _summary(r: dict[str, Any]) -> dict[str, Any]:
    return {"full_name": r.get("full_name"), "description": r.get("description"), "url": r.get("html_url"),
            "stars": r.get("stargazers_count"), "forks": r.get("forks_count"), "language": r.get("language"),
            "license": (r.get("license") or {}).get("spdx_id"), "topics": r.get("topics", []),
            "updated_at": r.get("pushed_at"), "archived": r.get("archived")}


async def search_repositories(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "query")
    res = await get_json(ctx, f"{API}/search/repositories", SERVICE, headers=HEADERS, params={
        "q": data["query"], "sort": data.get("sort") or "stars", "per_page": clamp(data.get("limit"), 10, 1, 50)})
    return {"total": res.get("total_count"), "repositories": [_summary(r) for r in res.get("items", [])]}


async def get_repository(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    repo = _repo(data)
    r = await get_json(ctx, f"{API}/repos/{repo}", SERVICE, headers=HEADERS)
    out = {**_summary(r), "open_issues": r.get("open_issues_count"), "default_branch": r.get("default_branch"),
           "homepage": r.get("homepage"), "created_at": r.get("created_at")}
    try:
        rel = await get_json(ctx, f"{API}/repos/{repo}/releases/latest", SERVICE, headers=HEADERS)
        out["latest_release"] = {"tag": rel.get("tag_name"), "published_at": rel.get("published_at"),
                                 "url": rel.get("html_url")}
    except ActionError:
        out["latest_release"] = None
    return out


async def get_readme(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    repo = _repo(data)
    limit = clamp(data.get("max_chars"), 20000, 500, 100000)
    text = await get_text(ctx, f"{API}/repos/{repo}/readme", SERVICE,
                          headers={**HEADERS, "Accept": "application/vnd.github.raw+json"})
    return {"repo": repo, "readme": text[:limit], "truncated": len(text) > limit}
