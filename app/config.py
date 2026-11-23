"""Configuración de LinkHub, leída de variables de entorno (ver .env.example)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    secret_key: str          # clave Fernet para cifrar credenciales en reposo
    api_key: str             # clave que usan los clientes MCP (Hermes)
    admin_password: str      # contraseña del panel web
    base_url: str            # URL pública/LAN del panel, usada para los redirect de OAuth
    allowed_hosts: tuple[str, ...]

    @property
    def db_path(self) -> Path:
        return self.data_dir / "linkhub.db"


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(
            f"Falta la variable de entorno {name}. Corré scripts/gen-secrets.sh o revisá .env"
        )
    return value


def load_settings() -> Settings:
    data_dir = Path(os.environ.get("LINKHUB_DATA_DIR", "./data")).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    hosts = os.environ.get("LINKHUB_ALLOWED_HOSTS", "*")
    return Settings(
        data_dir=data_dir,
        secret_key=_required("LINKHUB_SECRET_KEY"),
        api_key=_required("LINKHUB_API_KEY"),
        admin_password=_required("LINKHUB_ADMIN_PASSWORD"),
        base_url=os.environ.get("LINKHUB_BASE_URL", "http://localhost:8080").rstrip("/"),
        allowed_hosts=tuple(h.strip() for h in hosts.split(",") if h.strip()),
    )
