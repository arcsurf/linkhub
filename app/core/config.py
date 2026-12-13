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
    admin_password: str               # contraseña inicial del primer usuario (solo se usa si no hay usuarios)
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
    admin_username: str = "admin"     # primer usuario (administrador de la plataforma)
    admin_email: str = ""
    # Correo saliente (recuperación de contraseña). Sin smtp_host, la recuperación por email queda desactivada.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_security: str = "starttls"   # starttls | ssl | none
    allow_signup: bool = False        # registro abierto: cualquiera crea su propio tenant desde /signup
    language: str = "en"              # idioma por defecto del panel (cada usuario lo cambia con el selector)
    # API de servicio (/api/service/v1): la usa una app propia (p. ej. abcMarketing) como backend de integraciones.
    # Sin service_key, la API queda desactivada.
    service_key: str = ""
    # Orígenes a los que puede volver un link de conexión de la API de servicio (p. ej. https://app.abc.com).
    service_return_origins: tuple[str, ...] = ()

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_host and (self.smtp_from or self.smtp_user))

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


def _secret(name: str) -> str:
    """Valor de NAME o, si no está, el contenido del archivo NAME_FILE (secretos de Docker/Kubernetes)."""
    value = os.environ.get(name, "").strip()
    path = os.environ.get(name + "_FILE", "").strip()
    return value or (Path(path).read_text().strip() if path else "")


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
        admin_password=os.environ.get("LINKHUB_ADMIN_PASSWORD", "").strip(),
        base_url=os.environ.get("LINKHUB_BASE_URL", "http://localhost:8080").rstrip("/"),
        database_url=os.environ.get("DATABASE_URL", "").strip(),
        enabled_integrations=_csv(os.environ.get("LINKHUB_INTEGRATIONS", "")),
        auto_migrate=_bool(os.environ.get("LINKHUB_AUTO_MIGRATE", ""), True),
        execution_retention_days=int(os.environ.get("LINKHUB_EXECUTION_RETENTION_DAYS", "90") or 90),
        log_format=os.environ.get("LINKHUB_LOG_FORMAT", "text").strip().lower() or "text",
        allowed_hosts=_csv(os.environ.get("LINKHUB_ALLOWED_HOSTS", "*")) or ("*",),
        provider_apps=load_provider_apps(),
        admin_username=os.environ.get("LINKHUB_ADMIN_USERNAME", "admin").strip().lower() or "admin",
        admin_email=os.environ.get("LINKHUB_ADMIN_EMAIL", "").strip().lower(),
        smtp_host=os.environ.get("LINKHUB_SMTP_HOST", "").strip(),
        smtp_port=int(os.environ.get("LINKHUB_SMTP_PORT", "587") or 587),
        smtp_user=os.environ.get("LINKHUB_SMTP_USER", "").strip(),
        smtp_password=_secret("LINKHUB_SMTP_PASSWORD"),
        smtp_from=os.environ.get("LINKHUB_SMTP_FROM", "").strip(),
        smtp_security=(os.environ.get("LINKHUB_SMTP_SECURITY", "starttls").strip().lower() or "starttls"),
        allow_signup=_bool(os.environ.get("LINKHUB_ALLOW_SIGNUP", ""), False),
        language=os.environ.get("LINKHUB_LANGUAGE", "en").strip().lower() or "en",
        service_key=_secret("LINKHUB_SERVICE_KEY"),
        service_return_origins=tuple(o.rstrip("/") for o in _csv(os.environ.get("LINKHUB_SERVICE_RETURN_ORIGINS", ""))),
    )
