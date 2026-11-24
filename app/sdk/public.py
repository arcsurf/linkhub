"""Helpers para conectores de datos públicos (auth_type="none").

- ``get_json``: GET con User-Agent identificable y caché corta en memoria (las APIs públicas tienen cuotas).
- ``fetch_public_url``: descarga una URL que eligió el usuario/modelo, bloqueando IPs privadas (SSRF): un feed
  RSS nunca puede apuntar a la red interna de LinkHub (Postgres, metadata de la nube, el router…).
- ``parse_xml``: XML con defusedxml (sin entidades externas ni "billion laughs").
"""

from __future__ import annotations

import asyncio
import ipaddress
import json
import socket
import time
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from defusedxml import ElementTree as SafeET

from . import ActionContext, ActionError, raise_for_api

USER_AGENT = "LinkHub/2.0 (self-hosted MCP integration hub)"
_CACHE: dict[str, tuple[float, Any]] = {}
_CACHE_MAX = 512


def _cache_key(url: str, params: dict[str, Any] | None, headers: dict[str, str] | None) -> str:
    return json.dumps([url, sorted((params or {}).items()), sorted((headers or {}).items())], default=str)


async def get_json(ctx: ActionContext, url: str, service: str, *, params: dict[str, Any] | None = None,
                   headers: dict[str, str] | None = None, ttl: int = 300) -> Any:
    key = _cache_key(url, params, headers)
    now = time.monotonic()
    hit = _CACHE.get(key)
    if ttl and hit and hit[0] > now:
        return hit[1]
    resp = await ctx.http.get(url, params=params, follow_redirects=True,
                              headers={"User-Agent": USER_AGENT, "Accept": "application/json", **(headers or {})})
    if resp.status_code == 404:
        raise ActionError(f"{service}: no se encontró el recurso", status=404)
    raise_for_api(resp, service)
    data = resp.json()
    if ttl:
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.clear()
        _CACHE[key] = (now + ttl, data)
    return data


async def get_text(ctx: ActionContext, url: str, service: str, *, params: dict[str, Any] | None = None,
                   headers: dict[str, str] | None = None) -> str:
    resp = await ctx.http.get(url, params=params, follow_redirects=True,
                              headers={"User-Agent": USER_AGENT, **(headers or {})})
    raise_for_api(resp, service)
    return resp.text


def clear_cache() -> None:
    _CACHE.clear()


# --------------------------------------------------------------------------- SSRF
def _is_public_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


async def _check_host(host: str, port: int) -> None:
    if not host:
        raise ActionError("URL sin host")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ActionError(f"No se pudo resolver {host}") from exc
    for info in infos:
        if not _is_public_ip(info[4][0]):
            raise ActionError(f"{host} apunta a una dirección privada o reservada: no se permite (SSRF)")


async def fetch_public_url(ctx: ActionContext, url: str, *, max_bytes: int = 2_000_000,
                           max_redirects: int = 3, accept: str = "*/*") -> httpx.Response:
    """GET a una URL pública arbitraria, validando cada salto de redirección contra IPs privadas."""
    for _ in range(max_redirects + 1):
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https"):
            raise ActionError("Solo se permiten URLs http(s)")
        await _check_host(parsed.hostname or "", parsed.port or (443 if parsed.scheme == "https" else 80))
        async with ctx.http.stream("GET", url, follow_redirects=False, timeout=20,
                                   headers={"User-Agent": USER_AGENT, "Accept": accept}) as resp:
            if resp.is_redirect and resp.headers.get("location"):
                url = urljoin(url, resp.headers["location"])
                continue
            body = bytearray()
            async for chunk in resp.aiter_bytes():
                body += chunk
                if len(body) > max_bytes:
                    raise ActionError(f"La respuesta supera {max_bytes // 1_000_000} MB")
            out = httpx.Response(resp.status_code, headers=resp.headers, content=bytes(body), request=resp.request)
        raise_for_api(out, parsed.hostname or "sitio")
        return out
    raise ActionError("Demasiadas redirecciones")


# --------------------------------------------------------------------------- XML
def parse_xml(data: bytes | str):
    try:
        return SafeET.fromstring(data)
    except Exception as exc:  # noqa: BLE001 - defusedxml/expat lanzan varios tipos
        raise ActionError(f"El contenido no es XML válido: {type(exc).__name__}") from exc


def strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]
