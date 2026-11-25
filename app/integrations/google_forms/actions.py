"""Google Forms API v1."""

from __future__ import annotations

from typing import Any

from app.sdk import ActionContext
from app.sdk.http import call, require
from app.sdk.schema import clamp

API = "https://forms.googleapis.com/v1/forms"
SERVICE = "Google Forms"


async def get_form(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "form_id")
    f = await call(ctx, "GET", f"{API}/{data['form_id']}", SERVICE)
    return {"form_id": f.get("formId"), "title": (f.get("info") or {}).get("title"),
            "description": (f.get("info") or {}).get("description"), "responder_url": f.get("responderUri"),
            "questions": [{"question_id": ((i.get("questionItem") or {}).get("question") or {}).get("questionId"),
                           "title": i.get("title")} for i in f.get("items", []) if i.get("questionItem")]}


async def list_responses(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "form_id")
    form = await get_form(ctx, data)
    titles = {q["question_id"]: q["title"] for q in form["questions"]}
    res = await call(ctx, "GET", f"{API}/{data['form_id']}/responses", SERVICE,
                     params={"pageSize": clamp(data.get("limit"), 50, 1, 5000)})
    out = []
    for r in res.get("responses", []):
        answers = {}
        for qid, ans in (r.get("answers") or {}).items():
            vals = [v.get("value") for v in ((ans.get("textAnswers") or {}).get("answers") or [])]
            answers[titles.get(qid, qid)] = vals[0] if len(vals) == 1 else vals
        out.append({"response_id": r.get("responseId"), "submitted_at": r.get("lastSubmittedTime"),
                    "email": r.get("respondentEmail"), "answers": answers})
    return {"title": form["title"], "responses": out}


async def create_form(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    require(data, "title")
    f = await call(ctx, "POST", API, SERVICE, json={"info": {"title": data["title"]}})
    reqs = []
    if data.get("description"):
        reqs.append({"updateFormInfo": {"info": {"description": data["description"]}, "updateMask": "description"}})
    for i, q in enumerate(data.get("questions") or []):
        reqs.append({"createItem": {"location": {"index": i}, "item": {
            "title": q, "questionItem": {"question": {"required": False, "textQuestion": {"paragraph": False}}}}}})
    if reqs:
        await call(ctx, "POST", f"{API}/{f['formId']}:batchUpdate", SERVICE, json={"requests": reqs})
    return {"form_id": f["formId"], "responder_url": f.get("responderUri"),
            "edit_url": f"https://docs.google.com/forms/d/{f['formId']}/edit"}
