"""Prueba de una app OAuth sin que nadie inicie sesión.

1. Token: se canjea un código inválido a propósito. Si el proveedor responde "cliente inválido", el Client ID o el
   secret están mal; si responde "código inválido", aceptó las credenciales (falló solo el código, como se esperaba).
2. Autorización: se abre la pantalla de autorización con la redirect URI de LinkHub, sin seguir redirecciones. Si el
   proveedor muestra un error de redirect URI o de cliente, se informa.

No es infalible (cada proveedor redacta sus errores distinto): la prueba definitiva es "Probar con inicio de sesión".
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass
from typing import Any, Literal
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from ...sdk import Provider

Status = Literal["ok", "warn", "fail"]

# Errores que indican credenciales de cliente rechazadas.
CLIENT_BAD = re.compile(
    r"invalid_client|unauthorized_client|incorrect_client_credentials|client authentication failed|"
    r"error validating client secret|invalid client secret|invalid application id|error validating application|"
    r"invalid platform app|AADSTS7000215|AADSTS7000222|AADSTS700016|AADSTS90002|client_id.{0,40}(invalid|not found)|"
    r"oauth client was not found|authentication failed|bad client credentials|invalid client id|"
    r"missing or invalid client|comply with google|invalid_client_id|bad_client_secret|client_id is invalid|passed in client_id|"
    r"invalid client_id", re.I)
# Errores que indican que el cliente pasó y solo falló el código (lo esperado).
GRANT_OK = re.compile(
    r"invalid_grant|invalid_code|bad_verification_code|verification code|authorization code|invalid code|code (is )?invalid|"
    r"malformed auth code|AADSTS70000|AADSTS70008|AADSTS54005|code.{0,30}(expired|not found|invalid)|"
    r"value passed for the authorization code", re.I)
REDIRECT_BAD = re.compile(
    r"redirect_uri_mismatch|redirect[ _]uri.{0,60}(mismatch|does not match|not match|invalid|not registered|"
    r"not whitelisted|no coincide)|AADSTS50011|AADSTS90023|url blocked|invalid redirect|"
    r"the redirect uri .{0,40} is not", re.I)


@dataclass
class Check:
    name: str
    status: Status
    detail: str


def _body(resp: httpx.Response) -> str:
    try:
        return json.dumps(resp.json(), ensure_ascii=False)[:600]
    except ValueError:
        text = re.sub(r"<script.*?</script>|<style.*?</style>", " ", resp.text, flags=re.S | re.I)
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", text)).strip()[:600]


async def check_token_endpoint(http: httpx.AsyncClient, prov: Provider, client_id: str, client_secret: str,
                               redirect_uri: str) -> Check:
    name = "Client ID y secret"
    try:
        resp = await prov.exchange_code(http, code="linkhub-test-invalid-code", redirect_uri=redirect_uri,
                                        client_id=client_id, client_secret=client_secret,
                                        code_verifier="linkhub-test-verifier-0123456789-abcdefghij" if prov.pkce else None)
    except httpx.HTTPError as exc:
        return Check(name, "fail", f"No se pudo contactar a {prov.name}: {exc}")
    body = _body(resp)
    if resp.is_success and "access_token" in body:
        return Check(name, "warn", "El proveedor entregó un token con un código inválido; respuesta inesperada")
    if not prov.token_probe_reliable:
        return Check(name, "warn", f"{prov.name} no permite validar el secret sin un inicio de sesión real: usá "
                                   "'Probar con inicio de sesión'.")
    if CLIENT_BAD.search(body) or resp.status_code in (401, 404):
        hint = ""
        if prov.id == "x" and "Missing valid authorization header" in body:
            hint = (" El Client ID es válido, pero el secret no corresponde a esa app: suele pasar al pegar el "
                    "'API Key Secret' (OAuth 1.0a) en vez del 'OAuth 2.0 Client Secret', o si regeneraste el secret "
                    "después de copiarlo. En developer.x.com → tu app → Keys and tokens → OAuth 2.0 Client ID and "
                    "Client Secret → Regenerate, y pegá el nuevo. La app tiene que ser de tipo 'Web App, Automated "
                    "App or Bot' (cliente confidencial).")
        return Check(name, "fail", f"{prov.name} rechazó el Client ID o el secret.{hint} Respuesta: {body[:300]}")
    if prov.id == "x" and resp.status_code == 400 and '"invalid_request"' in body:
        # X valida primero la autenticación del cliente (401 si el secret no corresponde) y recién después el código:
        # un 400 invalid_request con el código de prueba significa que el Client ID y el secret fueron aceptados.
        return Check(name, "ok", f"{prov.name} aceptó las credenciales (rechazó solo el código de prueba, como se esperaba)")
    if GRANT_OK.search(body):
        return Check(name, "ok", f"{prov.name} aceptó las credenciales (rechazó solo el código de prueba, como se esperaba)")
    if REDIRECT_BAD.search(body):
        return Check(name, "warn", f"Credenciales aceptadas, pero {prov.name} objeta la redirect URI: {body[:300]}")
    return Check(name, "warn", f"Respuesta no concluyente ({resp.status_code}). Usá 'Probar con inicio de sesión'. "
                               f"Respuesta: {body[:300]}")


async def check_authorize_endpoint(http: httpx.AsyncClient, prov: Provider, client_id: str,
                                   redirect_uri: str) -> Check:
    name = "Pantalla de autorización y redirect URI"
    params: dict[str, str] = {"response_type": "code", "client_id": client_id, "state": "linkhub-test"}
    if prov.send_redirect_uri:
        params["redirect_uri"] = redirect_uri
    scopes = prov.test_scopes if prov.test_scopes is not None else prov.base_scopes
    if scopes:
        params[prov.scope_param] = prov.scope_separator.join(scopes)
    if prov.pkce:
        params.update(code_challenge="linkhub-test-challenge-0123456789abcdefghijklmnop", code_challenge_method="S256")
    url = f"{prov.authorize_url}?{urlencode({**prov.extra_authorize_params, **params})}"
    try:
        resp = await http.get(url, follow_redirects=False, headers={"Accept": "text/html"})
    except httpx.HTTPError as exc:
        return Check(name, "fail", f"No se pudo abrir la pantalla de autorización: {exc}")
    if resp.is_redirect:
        loc = resp.headers.get("location", "")
        err = parse_qs(urlparse(loc).query).get("error", [""])[0]
        if loc.startswith(redirect_uri) and err:
            desc = parse_qs(urlparse(loc).query).get("error_description", [""])[0]
            return Check(name, "warn", f"La redirect URI es válida, pero {prov.name} devolvió '{err}': {desc[:200]}")
        if REDIRECT_BAD.search(loc) or CLIENT_BAD.search(loc):
            return Check(name, "fail", f"{prov.name} rechazó el pedido: {loc[:300]}")
        return Check(name, "ok", "La pantalla de autorización abrió sin errores. Algunos proveedores validan el "
                                 "Client ID y la redirect URI recién al iniciar sesión.")
    body = _body(resp)
    if REDIRECT_BAD.search(body):
        return Check(name, "fail", f"La redirect URI no está registrada en la app de {prov.name}. Registrá "
                                   f"exactamente: {redirect_uri}")
    if CLIENT_BAD.search(body):
        return Check(name, "fail", f"{prov.name} no reconoce el Client ID. Detalle: {body[:300]}")
    if resp.status_code >= 400:
        return Check(name, "warn", f"{prov.name} respondió {resp.status_code}. Detalle: {body[:300]}")
    return Check(name, "ok", "La pantalla de autorización abrió sin errores. Algunos proveedores validan el "
                             "Client ID y la redirect URI recién al iniciar sesión.")


async def check_verify(http: httpx.AsyncClient, prov: Provider, fields: dict[str, Any]) -> Check:
    name = "Credenciales de la plataforma" if prov.kind == "app_key" else "Campos extra"
    if not prov.verify:
        return Check(name, "warn", "Sin verificación automática para este proveedor")
    try:
        status, detail = await prov.verify(http, fields)
    except httpx.HTTPError as exc:
        return Check(name, "fail", f"No se pudo contactar a {prov.name}: {exc}")
    return Check(name, status, detail)  # type: ignore[arg-type]


async def run_checks(http: httpx.AsyncClient, prov: Provider, app: tuple[str, str] | None,
                     redirect_uri: str, fields: dict[str, Any] | None = None) -> dict[str, Any]:
    if not app and not fields:
        checks = [Check("Credenciales", "fail", "La app no está configurada")]
    elif prov.kind == "app_key":
        checks = [await check_verify(http, prov, fields or {})]
    elif prov.kind == "token_fragment":
        checks = [await check_verify(http, prov, fields or {})]
    else:
        checks = [await check_token_endpoint(http, prov, app[0], app[1], redirect_uri),
                  await check_authorize_endpoint(http, prov, app[0], redirect_uri)]
        if prov.verify:
            checks.append(await check_verify(http, prov, fields or {}))
    worst: Status = "fail" if any(c.status == "fail" for c in checks) else \
        "warn" if any(c.status == "warn" for c in checks) else "ok"
    return {"kind": "check", "status": worst, "at": time.time(), "checks": [asdict(c) for c in checks]}
