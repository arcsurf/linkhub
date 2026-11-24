"""Microsoft To Do (Microsoft Graph)."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from app.providers.microsoft.common import graph
from app.sdk import ActionContext, ActionError
from app.sdk.http import require
from app.sdk.schema import clamp


async def _list_id(ctx: ActionContext, data: dict[str, Any]) -> str:
    if data.get("list_id"):
        return quote(data["list_id"], safe="")
    res = await graph(ctx, "GET", "/me/todo/lists")
    for lst in res.get("value", []):
        if lst.get("wellknownListName") == "defaultList":
            return quote(lst["id"], safe="")
    raise ActionError("No encontré la lista predeterminada; pasá list_id (ver list_task_lists)")


def _task(t: dict[str, Any]) -> dict[str, Any]:
    return {"id": t.get("id"), "title": t.get("title"), "status": t.get("status"),
            "importance": t.get("importance"), "due": (t.get("dueDateTime") or {}).get("dateTime"),
            "body": (t.get("body") or {}).get("content")}


async def list_task_lists(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    res = await graph(ctx, "GET", "/me/todo/lists")
    return {"lists": [{"id": x["id"], "name": x.get("displayName"), "default": x.get("wellknownListName") == "defaultList"}
                      for x in res.get("value", [])]}


async def list_tasks(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    params: dict[str, Any] = {"$top": clamp(data.get("top"), 50, 1, 100)}
    if not data.get("include_completed"):
        params["$filter"] = "status ne 'completed'"
    res = await graph(ctx, "GET", f"/me/todo/lists/{await _list_id(ctx, data)}/tasks", params=params)
    return {"tasks": [_task(t) for t in res.get("value", [])]}


async def create_task(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "title")
    body: dict[str, Any] = {"title": data["title"]}
    if data.get("body"):
        body["body"] = {"content": data["body"], "contentType": "text"}
    if data.get("due"):
        due = str(data["due"])
        body["dueDateTime"] = {"dateTime": due if "T" in due else f"{due}T00:00:00", "timeZone": data.get("time_zone") or "UTC"}
    if data.get("importance"):
        body["importance"] = data["importance"]
    t = await graph(ctx, "POST", f"/me/todo/lists/{await _list_id(ctx, data)}/tasks", json=body)
    return _task(t)


async def complete_task(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "task_id")
    t = await graph(ctx, "PATCH", f"/me/todo/lists/{await _list_id(ctx, data)}/tasks/{quote(data['task_id'], safe='')}",
                    json={"status": "completed"})
    return _task(t)
