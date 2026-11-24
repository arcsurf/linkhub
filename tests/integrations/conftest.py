"""Fixtures para testear integraciones contra APIs simuladas.

``api`` es un router: se registran respuestas por (método, URL sin query) y guarda cada request.
"""

from __future__ import annotations

import json
from typing import Any, Callable

import httpx
import pytest
from cryptography.fernet import Fernet

from app.core.config import Settings
from app.core.hub import build_hub
from app.core.tenancy import DEFAULT_TENANT

from ..conftest import fresh_db_url


class Router:
    def __init__(self):
        self.routes: dict[tuple[str, str], Callable[[httpx.Request], httpx.Response] | httpx.Response] = {}
        self.calls: list[httpx.Request] = []

    def add(self, method: str, url: str, response: Any = None, status: int = 200, **kw: Any) -> None:
        if callable(response) or isinstance(response, httpx.Response):
            self.routes[(method.upper(), url)] = response
        else:
            self.routes[(method.upper(), url)] = httpx.Response(status, json=response if response is not None else {}, **kw)

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.calls.append(req)
        key = (req.method, str(req.url.copy_with(query=None)))
        handler = self.routes.get(key)
        if handler is None:
            return httpx.Response(404, json={"error": f"ruta no simulada {key}"})
        return handler(req) if callable(handler) else handler

    def last(self, method: str, url: str) -> httpx.Request:
        for req in reversed(self.calls):
            if req.method == method and str(req.url.copy_with(query=None)) == url:
                return req
        raise AssertionError(f"no hubo {method} {url}")

    @staticmethod
    def body(req: httpx.Request) -> Any:
        return json.loads(req.content)


@pytest.fixture
def api():
    return Router()


@pytest.fixture
def ihub(tmp_path, api, monkeypatch):
    monkeypatch.setenv("LINKHUB_DATA_DIR", str(tmp_path))
    settings = Settings(data_dir=tmp_path, secret_keys=(Fernet.generate_key().decode(),), api_key="k",
                        admin_password="p", base_url="https://linkhub.test", database_url=fresh_db_url())
    return build_hub(settings, http=httpx.AsyncClient(transport=httpx.MockTransport(api)))


@pytest.fixture
def anyio_backend():
    return "asyncio"


def connect(hub, integration_id: str, creds: dict[str, Any] | None = None) -> int:
    return hub.repo.add_connection(DEFAULT_TENANT, integration_id, creds or {"access_token": "tok"}, "test")
