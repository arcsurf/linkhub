"""Google Contactos (People API)."""

from __future__ import annotations

from typing import Any

from app.sdk import ActionContext
from app.sdk.http import call, require
from app.sdk.schema import clamp

API = "https://people.googleapis.com/v1"
SERVICE = "Google Contactos"
FIELDS = "names,emailAddresses,phoneNumbers,organizations"


def _person(p: dict[str, Any]) -> dict[str, Any]:
    return {"resource_name": p.get("resourceName"),
            "name": ((p.get("names") or [{}])[0]).get("displayName"),
            "emails": [e.get("value") for e in p.get("emailAddresses", [])],
            "phones": [t.get("value") for t in p.get("phoneNumbers", [])],
            "organization": ((p.get("organizations") or [{}])[0]).get("name")}


async def search_contacts(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "query")
    # La API pide un pedido "de calentamiento" con query vacía para actualizar su caché.
    await call(ctx, "GET", f"{API}/people:searchContacts", SERVICE, params={"query": "", "readMask": FIELDS})
    res = await call(ctx, "GET", f"{API}/people:searchContacts", SERVICE,
                     params={"query": data["query"], "readMask": FIELDS, "pageSize": clamp(data.get("limit"), 10, 1, 30)})
    return {"contacts": [_person(r.get("person", {})) for r in res.get("results", [])]}


async def list_contacts(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    params: dict[str, Any] = {"personFields": FIELDS, "pageSize": clamp(data.get("limit"), 50, 1, 1000),
                              "sortOrder": "LAST_MODIFIED_DESCENDING"}
    if data.get("page_token"):
        params["pageToken"] = data["page_token"]
    res = await call(ctx, "GET", f"{API}/people/me/connections", SERVICE, params=params)
    return {"contacts": [_person(p) for p in res.get("connections", [])], "next_page_token": res.get("nextPageToken")}


async def create_contact(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "name")
    body: dict[str, Any] = {"names": [{"unstructuredName": data["name"]}]}
    if data.get("email"):
        body["emailAddresses"] = [{"value": data["email"]}]
    if data.get("phone"):
        body["phoneNumbers"] = [{"value": data["phone"]}]
    if data.get("organization"):
        body["organizations"] = [{"name": data["organization"]}]
    return _person(await call(ctx, "POST", f"{API}/people:createContact", SERVICE,
                              params={"personFields": FIELDS}, json=body))
