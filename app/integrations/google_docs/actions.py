"""Google Docs API v1."""

from __future__ import annotations

from typing import Any

from app.sdk import ActionContext
from app.sdk.http import call, require

API = "https://docs.googleapis.com/v1/documents"
SERVICE = "Google Docs"
MAX_TEXT = 200_000


def _plain_text(doc: dict[str, Any]) -> str:
    out: list[str] = []

    def walk(content: list[dict[str, Any]]) -> None:
        for el in content:
            if "paragraph" in el:
                for run in el["paragraph"].get("elements", []):
                    out.append((run.get("textRun") or {}).get("content", ""))
            elif "table" in el:
                for row in el["table"].get("tableRows", []):
                    for cell in row.get("tableCells", []):
                        walk(cell.get("content", []))
            elif "tableOfContents" in el:
                walk(el["tableOfContents"].get("content", []))

    walk((doc.get("body") or {}).get("content", []))
    return "".join(out)


def _url(doc_id: str) -> str:
    return f"https://docs.google.com/document/d/{doc_id}/edit"


async def get_document(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "document_id")
    doc = await call(ctx, "GET", f"{API}/{data['document_id']}", SERVICE)
    text = _plain_text(doc)
    return {"document_id": doc.get("documentId"), "title": doc.get("title"), "url": _url(doc.get("documentId", "")),
            "text": text[:MAX_TEXT], "truncated": len(text) > MAX_TEXT}


async def _insert(ctx: ActionContext, doc_id: str, text: str) -> None:
    await call(ctx, "POST", f"{API}/{doc_id}:batchUpdate", SERVICE,
               json={"requests": [{"insertText": {"endOfSegmentLocation": {}, "text": text}}]})


async def create_document(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "title")
    doc = await call(ctx, "POST", API, SERVICE, json={"title": data["title"]})
    if data.get("text"):
        await _insert(ctx, doc["documentId"], data["text"])
    return {"document_id": doc["documentId"], "title": doc.get("title"), "url": _url(doc["documentId"])}


async def append_text(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "document_id", "text")
    text = data["text"] if not data.get("new_paragraph", True) else "\n" + data["text"]
    await _insert(ctx, data["document_id"], text)
    return {"document_id": data["document_id"], "appended_chars": len(text), "url": _url(data["document_id"])}
