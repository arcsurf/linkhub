"""Errores del núcleo con código estable (los ven Hermes y otros clientes MCP)."""

from __future__ import annotations

from typing import Any


class HubError(Exception):
    def __init__(self, code: str, message: str, **details: Any):
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details

    def as_dict(self) -> dict[str, Any]:
        return {"status": "failed", "error": {"code": self.code, "message": self.message, **self.details}}
