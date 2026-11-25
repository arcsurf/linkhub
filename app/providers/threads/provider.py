"""Threads (Meta) con la Threads API: token de larga duración (60 días) que se renueva solo."""

import os
import time
from typing import Any

import httpx

from app.sdk import Provider, raise_for_api

GRAPH = "https://graph.threads.net"


async def _finalize(http: httpx.AsyncClient, token: dict[str, Any], client_id: str, client_secret: str) -> dict[str, Any]:
    resp = await http.get(f"{GRAPH}/access_token", params={
        "grant_type": "th_exchange_token", "client_secret": client_secret, "access_token": token["access_token"]})
    raise_for_api(resp, "Threads (token de larga duración)")
    long = resp.json()
    return {"access_token": long["access_token"], "expires_at": time.time() + int(long.get("expires_in", 0)),
            "user_id": str(token.get("user_id") or "") or None}


async def _refresh(http: httpx.AsyncClient, creds: dict[str, Any], client_id: str, client_secret: str) -> dict[str, Any]:
    resp = await http.get(f"{GRAPH}/refresh_access_token",
                          params={"grant_type": "th_refresh_token", "access_token": creds["access_token"]})
    raise_for_api(resp, "Threads (renovación del token)")
    d = resp.json()
    return {**creds, "access_token": d["access_token"], "expires_at": time.time() + int(d.get("expires_in", 0))}


PROVIDER = Provider(
    id="threads",
    name="Threads",
    authorize_url="https://threads.net/oauth/authorize",
    token_url=f"{GRAPH}/oauth/access_token",
    developer_portal="https://developers.facebook.com/apps",
    scope_separator=",",
    base_scopes=["threads_basic"],
    finalize=_finalize,
    refresh=_refresh,
    refresh_before_seconds=7 * 24 * 3600,
    client_id_label="Threads App ID",
    client_secret_label="Threads App Secret",
    test_scopes=["threads_basic"],
    setup_steps=[
        "En developers.facebook.com creá una app con el caso de uso 'Acceder a la API de Threads'.",
        "Casos de uso → Threads API → Configuración: agregá los permisos threads_basic y threads_content_publish.",
        "En 'Callback URLs' (redirect) pegá la redirect URI de abajo (también como Uninstall/Delete callback).",
        "Configuración de la app → Básica: copiá el Threads App ID y el Threads App Secret (no los de Facebook).",
        "Mientras la app esté en desarrollo, agregá tu cuenta de Threads como Threads Tester y aceptá la invitación "
        "en threads.net → Configuración → Cuenta → Permisos de sitios web.",
    ],
)
