"""Cifrado de credenciales en reposo, hash de contraseñas y de API keys.

Cifrado por tenant (envelope encryption): cada tenant tiene su propia clave de datos (DEK, una clave Fernet
aleatoria) y todas sus credenciales se cifran con ella. La DEK se guarda en la base cifrada con la clave maestra
(LINKHUB_SECRET_KEY / LINKHUB_SECRET_KEYS, que admite rotación). Así, las credenciales de un cliente no se pueden
descifrar con la clave de otro, y borrar la DEK de un tenant deja ilegibles todos sus secretos.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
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


# ---------------------------------------------------------------------- cifrado por tenant
TENANT_PREFIX = "t1:"   # marca de "cifrado con la DEK del tenant"; sin prefijo = formato v1 (clave maestra)


def new_data_key() -> str:
    return Fernet.generate_key().decode()


# ---------------------------------------------------------------------- contraseñas (scrypt, stdlib)
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2 ** 15, 8, 1
PASSWORD_MIN = 10


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P,
                        maxmem=64 * 1024 * 1024, dklen=32)
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64(salt)}${_b64(dk)}"


def verify_password(password: str, stored: str | None) -> bool:
    """Compara en tiempo constante. Con stored=None igual hace el trabajo de scrypt (no revela si el usuario existe)."""
    try:
        algo, n, r, p, salt, dk = (stored or "").split("$")
        assert algo == "scrypt"
        n, r, p = int(n), int(r), int(p)
        salt_b, dk_b = _unb64(salt), _unb64(dk)
    except (ValueError, AssertionError):
        n, r, p, salt_b, dk_b, stored = _SCRYPT_N, _SCRYPT_R, _SCRYPT_P, b"x" * 16, b"\0" * 32, None
    got = hashlib.scrypt(password.encode(), salt=salt_b, n=n, r=r, p=p, maxmem=64 * 1024 * 1024, dklen=len(dk_b))
    return hmac.compare_digest(got, dk_b) and stored is not None


def N_(msg: str) -> str:
    """Marca de texto traducible (ver app/web/i18n.py)."""
    return msg


def password_problem(password: str, username: str = "") -> str | None:
    """Reglas mínimas (NIST 800-63B): largo, no igual al usuario. Devuelve el problema o None."""
    # En inglés: el panel traduce estos textos (app/web/locales). El 10 está fijo en el texto a propósito.
    if len(password) < PASSWORD_MIN:
        return N_("Password must be at least 10 characters")
    if len(password) > 256:
        return N_("Password is too long")
    if username and password.lower() == username.lower():
        return N_("Password cannot be the same as the username")
    return None


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
