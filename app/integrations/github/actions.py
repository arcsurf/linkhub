"""GitHub (OAuth App). Acepta también conexiones viejas hechas con token personal (credentials['token'])."""

from __future__ import annotations

from typing import Any

from app.sdk import ActionContext, ActionError, raise_for_api

API = "https://api.github.com"


def _h(ctx: ActionContext) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {ctx.credentials.get('access_token') or ctx.credentials['token']}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


async def get_me(ctx: ActionContext, _: dict[str, Any]) -> dict[str, Any]:
    r = await ctx.http.get(f"{API}/user", headers=_h(ctx))
    raise_for_api(r, "GitHub")
    d = r.json()
    return {"login": d.get("login"), "name": d.get("name"), "id": d.get("id"), "html_url": d.get("html_url")}


async def list_repos(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    per_page = max(1, min(int(data.get("per_page", 30)), 100))
    r = await ctx.http.get(
        f"{API}/user/repos",
        headers=_h(ctx),
        params={"per_page": per_page, "page": int(data.get("page", 1)), "sort": data.get("sort", "updated")},
    )
    raise_for_api(r, "GitHub")
    return {
        "repos": [
            {"full_name": x["full_name"], "private": x["private"], "html_url": x["html_url"],
             "description": x.get("description"), "updated_at": x.get("updated_at")}
            for x in r.json()
        ]
    }


def _repo(data: dict[str, Any]) -> str:
    repo = data.get("repo", "")
    if repo.count("/") != 1:
        raise ActionError("repo debe tener el formato dueño/nombre")
    return repo


async def list_issues(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    r = await ctx.http.get(f"{API}/repos/{_repo(data)}/issues", headers=_h(ctx),
                           params={"state": data.get("state", "open"), "per_page": 50})
    raise_for_api(r, "GitHub")
    return {"issues": [{"number": i["number"], "title": i["title"], "state": i["state"], "html_url": i["html_url"]}
                       for i in r.json() if "pull_request" not in i]}


async def create_issue(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    if not data.get("title"):
        raise ActionError("title es obligatorio")
    payload = {k: data[k] for k in ("title", "body", "labels", "assignees") if k in data}
    r = await ctx.http.post(f"{API}/repos/{_repo(data)}/issues", headers=_h(ctx), json=payload)
    raise_for_api(r, "GitHub")
    d = r.json()
    return {"number": d["number"], "html_url": d["html_url"]}


async def describe_account(ctx: ActionContext) -> str | None:
    me = await get_me(ctx, {})
    return f"@{me['login']}"

