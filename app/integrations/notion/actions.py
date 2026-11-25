"""Notion API (versión 2022-06-28). Solo ve las páginas que el usuario compartió con la integración."""

from __future__ import annotations

from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import call, require
from app.sdk.schema import clamp

API = "https://api.notion.com/v1"
SERVICE = "Notion"
HEADERS = {"Notion-Version": "2022-06-28"}


async def _n(ctx: ActionContext, method: str, path: str, **kw: Any) -> Any:
    return await call(ctx, method, f"{API}{path}", SERVICE, headers=HEADERS, **kw)


def _plain(rich: list[dict[str, Any]] | None) -> str:
    return "".join(r.get("plain_text", "") for r in rich or [])


def _title(obj: dict[str, Any]) -> str:
    if obj.get("object") == "database":
        return _plain(obj.get("title"))
    for prop in (obj.get("properties") or {}).values():
        if prop.get("type") == "title":
            return _plain(prop.get("title"))
    return ""


def _summary(o: dict[str, Any]) -> dict[str, Any]:
    return {"id": o.get("id"), "type": o.get("object"), "title": _title(o), "url": o.get("url"),
            "last_edited": o.get("last_edited_time")}


def _paragraphs(text: str) -> list[dict[str, Any]]:
    return [{"object": "block", "type": "paragraph",
             "paragraph": {"rich_text": [{"type": "text", "text": {"content": line[:2000]}}]}}
            for line in str(text).split("\n") if line.strip()][:100]


async def search(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    body: dict[str, Any] = {"query": data.get("query") or "", "page_size": clamp(data.get("limit"), 20, 1, 100)}
    if data.get("type") in ("page", "database"):
        body["filter"] = {"property": "object", "value": data["type"]}
    res = await _n(ctx, "POST", "/search", json=body)
    return {"results": [_summary(o) for o in res.get("results", [])]}


async def get_page(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "page_id")
    page = await _n(ctx, "GET", f"/pages/{data['page_id']}")
    blocks = await _n(ctx, "GET", f"/blocks/{data['page_id']}/children", params={"page_size": 100})
    lines = []
    for b in blocks.get("results", []):
        content = b.get(b.get("type", ""), {}) or {}
        text = _plain(content.get("rich_text"))
        if b.get("type", "").startswith("heading"):
            text = "#" * int(b["type"][-1]) + " " + text
        elif b.get("type") in ("bulleted_list_item", "numbered_list_item", "to_do"):
            text = ("[x] " if content.get("checked") else "[ ] " if b["type"] == "to_do" else "- ") + text
        if text.strip():
            lines.append(text)
    return {**_summary(page), "text": "\n".join(lines)[:50000], "has_more_blocks": blocks.get("has_more", False)}


async def create_page(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "parent_page_id", "title")
    body = {"parent": {"page_id": data["parent_page_id"]},
            "properties": {"title": {"title": [{"type": "text", "text": {"content": data["title"]}}]}},
            "children": _paragraphs(data.get("text") or "")}
    return _summary(await _n(ctx, "POST", "/pages", json=body))


async def append_text(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "page_id", "text")
    children = _paragraphs(data["text"])
    if not children:
        raise ActionError("text está vacío")
    await _n(ctx, "PATCH", f"/blocks/{data['page_id']}/children", json={"children": children})
    return {"page_id": data["page_id"], "appended_blocks": len(children)}


async def query_database(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "database_id")
    body: dict[str, Any] = {"page_size": clamp(data.get("limit"), 25, 1, 100)}
    if isinstance(data.get("filter"), dict):
        body["filter"] = data["filter"]
    res = await _n(ctx, "POST", f"/databases/{data['database_id']}/query", json=body)
    rows = []
    for r in res.get("results", []):
        props = {}
        for name, p in (r.get("properties") or {}).items():
            t = p.get("type")
            v = p.get(t)
            if t in ("title", "rich_text"):
                v = _plain(v)
            elif t in ("select", "status"):
                v = (v or {}).get("name")
            elif t == "multi_select":
                v = [x.get("name") for x in v or []]
            elif t == "date":
                v = (v or {}).get("start")
            elif t in ("people", "relation", "files", "rollup", "formula"):
                v = str(v)[:200]
            props[name] = v
        rows.append({"id": r.get("id"), "url": r.get("url"), "properties": props})
    return {"rows": rows, "has_more": res.get("has_more", False)}


async def describe_account(ctx: ActionContext) -> str | None:
    me = await _n(ctx, "GET", "/users/me")
    owner = (((me.get("bot") or {}).get("owner") or {}).get("user") or {})
    ws = (me.get("bot") or {}).get("workspace_name")
    return " · ".join(x for x in (owner.get("name"), ws) if x) or me.get("name")
