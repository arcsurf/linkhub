"""Open Library (Internet Archive): libros."""

from __future__ import annotations

import re
from typing import Any

from app.sdk import ActionContext, ActionError
from app.sdk.http import require
from app.sdk.public import get_json
from app.sdk.schema import clamp

API = "https://openlibrary.org"
SERVICE = "Open Library"


async def search_books(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "query")
    params: dict[str, Any] = {"q": data["query"], "limit": clamp(data.get("limit"), 10, 1, 50),
                              "fields": "key,title,author_name,first_publish_year,isbn,edition_count,cover_i,language"}
    if data.get("language"):
        params["language"] = data["language"]
    res = await get_json(ctx, f"{API}/search.json", SERVICE, params=params, ttl=3600)
    return {"total": res.get("numFound"), "books": [{
        "title": b.get("title"), "authors": b.get("author_name", []), "first_publish_year": b.get("first_publish_year"),
        "editions": b.get("edition_count"), "isbn": (b.get("isbn") or [None])[0],
        "cover": f"https://covers.openlibrary.org/b/id/{b['cover_i']}-M.jpg" if b.get("cover_i") else None,
        "url": f"{API}{b.get('key')}"} for b in res.get("docs", [])]}


async def get_book_by_isbn(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    isbn = re.sub(r"[^0-9Xx]", "", str(data.get("isbn") or ""))
    if len(isbn) not in (10, 13):
        raise ActionError("isbn debe tener 10 o 13 dígitos")
    b = await get_json(ctx, f"{API}/isbn/{isbn}.json", SERVICE, ttl=86400)
    return {"title": b.get("title"), "subtitle": b.get("subtitle"), "publishers": b.get("publishers", []),
            "publish_date": b.get("publish_date"), "pages": b.get("number_of_pages"), "isbn": isbn,
            "url": f"{API}{b.get('key')}"}
