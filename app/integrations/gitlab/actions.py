"""GitLab REST API v4."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from app.providers.gitlab.provider import BASE
from app.sdk import ActionContext
from app.sdk.http import call, require
from app.sdk.schema import clamp

API = f"{BASE}/api/v4"
SERVICE = "GitLab"


def _p(data: dict[str, Any]) -> str:
    return quote(str(data["project"]).strip().strip("/"), safe="")


async def get_me(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    me = await call(ctx, "GET", f"{API}/user", SERVICE)
    return {"username": me.get("username"), "name": me.get("name"), "id": me.get("id"), "web_url": me.get("web_url")}


async def list_projects(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    params: dict[str, Any] = {"membership": "true", "order_by": "last_activity_at",
                              "per_page": clamp(data.get("limit"), 20, 1, 100), "simple": "true"}
    if data.get("search"):
        params["search"] = data["search"]
    res = await call(ctx, "GET", f"{API}/projects", SERVICE, params=params)
    return {"projects": [{"id": p["id"], "path": p.get("path_with_namespace"), "description": p.get("description"),
                          "web_url": p.get("web_url"), "last_activity": p.get("last_activity_at")} for p in res]}


async def list_issues(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "project")
    res = await call(ctx, "GET", f"{API}/projects/{_p(data)}/issues", SERVICE,
                     params={"state": data.get("state") or "opened", "per_page": clamp(data.get("limit"), 20, 1, 100)})
    return {"issues": [{"iid": i["iid"], "title": i.get("title"), "state": i.get("state"), "labels": i.get("labels"),
                        "author": (i.get("author") or {}).get("username"), "web_url": i.get("web_url")} for i in res]}


async def create_issue(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "project", "title")
    body = {k: data[k] for k in ("title", "description") if data.get(k)}
    if data.get("labels"):
        body["labels"] = ",".join(data["labels"]) if isinstance(data["labels"], list) else data["labels"]
    i = await call(ctx, "POST", f"{API}/projects/{_p(data)}/issues", SERVICE, json=body)
    return {"iid": i.get("iid"), "web_url": i.get("web_url")}


async def list_merge_requests(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "project")
    res = await call(ctx, "GET", f"{API}/projects/{_p(data)}/merge_requests", SERVICE,
                     params={"state": data.get("state") or "opened", "per_page": clamp(data.get("limit"), 20, 1, 100)})
    return {"merge_requests": [{"iid": m["iid"], "title": m.get("title"), "state": m.get("state"),
                                "source": m.get("source_branch"), "target": m.get("target_branch"),
                                "author": (m.get("author") or {}).get("username"), "web_url": m.get("web_url")}
                               for m in res]}


async def describe_account(ctx: ActionContext) -> str | None:
    return f"@{(await get_me(ctx, {}))['username']}"
