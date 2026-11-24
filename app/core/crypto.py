"""Cifrado de credenciales en reposo (Fernet con rotación de claves) y hash de API keys."""

from __future__ import annotations

import hashlib
import json
import secrets
from typing import Any

from cryptography.fernet import Fernet, InvalidToken, MultiFernet


class Cipher:
    def __init__(self, keys: tuple[str, ...] | list[str]):
        if not keys:
            raise RuntimeError("Hace falta al menos una clave Fernet (LINKHUB_SECRET_KEY)")
        self._f = MultiFernet([Fernet(k.encode()) for k in keys])

    def encrypt(self, data: dict[str, Any]) -> str:
        return self._f.encrypt(json.dumps(data).encode()).decode()

    def decrypt(self, token: str) -> dict[str, Any]:
        try:
            return json.loads(self._f.decrypt(token.encode()))
        except InvalidToken as exc:
            raise RuntimeError("No se pudieron descifrar las credenciales (¿cambió LINKHUB_SECRET_KEY?)") from exc

    def rotate(self, token: str) -> str:
        """Re-cifra con la clave nueva (la primera de la lista)."""
        return self._f.rotate(token.encode()).decode()


API_KEY_PREFIX = "lhk_"


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def new_api_key() -> str:
    return API_KEY_PREFIX + secrets.token_urlsafe(32)


def key_preview(key: str) -> str:
    return key[:8] + "…" if len(key) > 8 else "…"
