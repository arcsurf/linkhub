"""Configuración de LinkHub, leída de variables de entorno (ver .env.example).

Local (VM / tu PC): SQLite en LINKHUB_DATA_DIR, sin nada más.
Nube: DATABASE_URL=postgresql+psycopg://…, varias réplicas detrás de un balanceador, migraciones con
``python -m app.core.db.migrate`` y LINKHUB_AUTO_MIGRATE=false.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

_CLIENT_ID_VAR = re.compile(r"^LINKHUB_([A-Z0-9_]+)_CLIENT_ID$")


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    secret_keys: tuple[str, ...]      # claves Fernet; la primera cifra, todas descifran (rotación)
    api_key: str                      # API key del tenant por defecto (Hermes); se siembra en la base
    admin_password: str               # contraseña del panel web
    base_url: str                     # URL pública/LAN del panel, base de los redirect de OAuth
    database_url: str = ""
    enabled_integrations: tuple[str, ...] = ()   # vacío = todas
    auto_migrate: bool = True
    execution_retention_days: int = 90
    log_format: str = "text"          # "text" o "json"
    allowed_hosts: tuple[str, ...] = field(default=("*",))
    # Apps OAuth de la plataforma: {proveedor: (client_id, client_secret)}. Las configura quien opera LinkHub
    # (variables de entorno o el gestor de secretos de la nube); los usuarios solo inician sesión.
    provider_apps: dict[str, tuple[str, str]] = field(default_factory=dict)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "linkhub.db"

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{self.db_path}"

    @property
    def secret_key(self) -> str:
        return self.secret_keys[0]

    @property
    def https(self) -> bool:
        return self.base_url.startswith("https://")


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Falta la variable de entorno {name}. Corré scripts/gen-secrets.sh o revisá .env")
    return value


def _csv(value: str) -> tuple[str, ...]:
    return tuple(x.strip() for x in value.split(",") if x.strip())


def _bool(value: str, default: bool) -> bool:
    if not value.strip():
        return default
    return value.strip().lower() in ("1", "true", "yes", "si", "sí", "on")


def provider_env_names(provider_id: str) -> tuple[str, str]:
    p = provider_id.upper()
    return f"LINKHUB_{p}_CLIENT_ID", f"LINKHUB_{p}_CLIENT_SECRET"


def load_provider_apps(environ: dict[str, str] | os._Environ = os.environ) -> dict[str, tuple[str, str]]:
    """Lee LINKHUB_<PROVEEDOR>_CLIENT_ID y LINKHUB_<PROVEEDOR>_CLIENT_SECRET (o _CLIENT_SECRET_FILE)."""
    apps: dict[str, tuple[str, str]] = {}
    for name, value in environ.items():
        m = _CLIENT_ID_VAR.match(name)
        if not m or not value.strip():
            continue
        prefix = f"LINKHUB_{m.group(1)}_CLIENT_SECRET"
        secret = environ.get(prefix, "").strip()
        secret_file = environ.get(prefix + "_FILE", "").strip()
        if not secret and secret_file:
            secret = Path(secret_file).read_text().strip()
        if not secret:
            raise RuntimeError(f"Está {name} pero falta {prefix} (o {prefix}_FILE)")
        apps[m.group(1).lower()] = (value.strip(), secret)
    return apps


def load_settings() -> Settings:
    data_dir = Path(os.environ.get("LINKHUB_DATA_DIR", "./data")).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    keys = _csv(os.environ.get("LINKHUB_SECRET_KEYS", "")) or (_required("LINKHUB_SECRET_KEY"),)
    return Settings(
        data_dir=data_dir,
        secret_keys=keys,
        api_key=_required("LINKHUB_API_KEY"),
        admin_password=_required("LINKHUB_ADMIN_PASSWORD"),
        base_url=os.environ.get("LINKHUB_BASE_URL", "http://localhost:8080").rstrip("/"),
        database_url=os.environ.get("DATABASE_URL", "").strip(),
        enabled_integrations=_csv(os.environ.get("LINKHUB_INTEGRATIONS", "")),
        auto_migrate=_bool(os.environ.get("LINKHUB_AUTO_MIGRATE", ""), True),
        execution_retention_days=int(os.environ.get("LINKHUB_EXECUTION_RETENTION_DAYS", "90") or 90),
        log_format=os.environ.get("LINKHUB_LOG_FORMAT", "text").strip().lower() or "text",
        allowed_hosts=_csv(os.environ.get("LINKHUB_ALLOWED_HOSTS", "*")) or ("*",),
        provider_apps=load_provider_apps(),
    )
