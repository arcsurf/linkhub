"""Google Tasks API v1."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from app.sdk import ActionContext
from app.sdk.http import call, require
from app.sdk.schema import clamp

API = "https://tasks.googleapis.com/tasks/v1"
SERVICE = "Google Tasks"


def _list(data: dict[str, Any]) -> str:
    return quote(data.get("tasklist_id") or "@default", safe="@")


def _task(t: dict[str, Any]) -> dict[str, Any]:
    return {"id": t.get("id"), "title": t.get("title"), "notes": t.get("notes"), "status": t.get("status"),
            "due": t.get("due"), "completed": t.get("completed"), "parent": t.get("parent")}


async def list_task_lists(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    res = await call(ctx, "GET", f"{API}/users/@me/lists", SERVICE, params={"maxResults": 100})
    return {"task_lists": [{"id": x["id"], "title": x.get("title")} for x in res.get("items", [])]}


async def list_tasks(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    params = {"showCompleted": str(bool(data.get("show_completed"))).lower(), "showHidden": "false",
              "maxResults": clamp(data.get("max_results"), 50, 1, 100)}
    if data.get("due_max"):
        params["dueMax"] = data["due_max"]
    res = await call(ctx, "GET", f"{API}/lists/{_list(data)}/tasks", SERVICE, params=params)
    return {"tasks": [_task(t) for t in res.get("items", [])]}


async def create_task(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "title")
    body = {k: data[k] for k in ("title", "notes") if data.get(k)}
    if data.get("due"):
        due = str(data["due"])
        body["due"] = due if "T" in due else f"{due}T00:00:00.000Z"  # la API solo guarda la fecha
    t = await call(ctx, "POST", f"{API}/lists/{_list(data)}/tasks", SERVICE, json=body)
    return _task(t)


async def complete_task(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "task_id")
    t = await call(ctx, "PATCH", f"{API}/lists/{_list(data)}/tasks/{quote(data['task_id'], safe='')}", SERVICE,
                   json={"status": "completed"})
    return _task(t)
