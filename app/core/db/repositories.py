"""Acceso a datos. Toda query que toque datos de usuario filtra por tenant_id.

Las credenciales (de conexiones y de apps OAuth) se guardan cifradas con la clave propia de cada tenant (ver
crypto.py); nunca en claro.
"""

from __future__ import annotations

import json
import secrets
import time
import uuid
from typing import Any

from sqlalchemy import Engine, and_, delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError

from ..crypto import (TENANT_PREFIX, Cipher, hash_api_key, hash_password, hash_token, new_data_key, new_token,
                      verify_password)
from .tables import (api_keys, connections, executions, integration_events, login_attempts, oauth_states,
                     password_resets, provider_apps, tenants, users, app_settings)

STATE_TTL_SECONDS = 600
RESET_TTL_SECONDS = 1800


class TenantDisabled(RuntimeError):
    pass


class Repository:
    def __init__(self, engine: Engine, cipher: Cipher):
        self.engine = engine
        self.cipher = cipher            # clave maestra: solo cifra las claves de los tenants (y datos v1)
        self._tenant_ciphers: dict[str, Cipher] = {}

    # ------------------------------------------------------------------ cifrado por tenant
    def _tenant_cipher(self, tenant_id: str) -> Cipher:
        cached = self._tenant_ciphers.get(tenant_id)
        if cached:
            return cached
        with self.engine.begin() as c:
            row = c.execute(select(tenants.c.dek_enc).where(tenants.c.id == tenant_id)).first()
            if row is None:   # tenants creados antes de existir la tabla (o por código viejo): se dan de alta
                c.execute(insert(tenants).values(id=tenant_id, name=tenant_id, created_at=time.time()))
            dek_enc = row[0] if row else None
            if not dek_enc:
                dek_enc = self.cipher.encrypt({"k": new_data_key()})
                # Solo la escribe si sigue vacía (otra réplica pudo crearla al mismo tiempo).
                c.execute(update(tenants).where(and_(tenants.c.id == tenant_id, tenants.c.dek_enc.is_(None)))
                          .values(dek_enc=dek_enc))
                dek_enc = c.execute(select(tenants.c.dek_enc).where(tenants.c.id == tenant_id)).scalar_one()
        cipher = Cipher([self.cipher.decrypt(dek_enc)["k"]])
        self._tenant_ciphers[tenant_id] = cipher
        return cipher

    def _enc(self, tenant_id: str, data: dict[str, Any]) -> str:
        return TENANT_PREFIX + self._tenant_cipher(tenant_id).encrypt(data)

    def _dec(self, tenant_id: str, token: str) -> dict[str, Any]:
        if token.startswith(TENANT_PREFIX):
            return self._tenant_cipher(tenant_id).decrypt(token[len(TENANT_PREFIX):])
        return self.cipher.decrypt(token)   # formato v1, antes de ensure_tenant_keys

    def ensure_tenant_keys(self) -> int:
        """Crea la clave de cada tenant y re-cifra con ella lo que quedó con la clave maestra. Idempotente."""
        moved = 0
        with self.engine.connect() as c:
            tenant_ids = [r[0] for r in c.execute(select(tenants.c.id)).all()]
        for tid in tenant_ids:
            self._tenant_cipher(tid)
            with self.engine.begin() as c:
                for r in c.execute(select(connections.c.id, connections.c.credentials_enc)
                                   .where(connections.c.tenant_id == tid)).all():
                    if not r[1].startswith(TENANT_PREFIX):
                        c.execute(update(connections).where(connections.c.id == r[0])
                                  .values(credentials_enc=self._enc(tid, self.cipher.decrypt(r[1]))))
                        moved += 1
                for r in c.execute(select(provider_apps.c.provider, provider_apps.c.client_secret_enc)
                                   .where(provider_apps.c.tenant_id == tid)).all():
                    if not r[1].startswith(TENANT_PREFIX):
                        c.execute(update(provider_apps).where(and_(provider_apps.c.tenant_id == tid,
                                                                   provider_apps.c.provider == r[0]))
                                  .values(client_secret_enc=self._enc(tid, self.cipher.decrypt(r[1]))))
                        moved += 1
        return moved

    def rotate_master_key(self) -> int:
        """Re-cifra las claves de los tenants con la primera clave maestra (tras sumar una en LINKHUB_SECRET_KEYS)."""
        n = 0
        with self.engine.begin() as c:
            for r in c.execute(select(tenants.c.id, tenants.c.dek_enc).where(tenants.c.dek_enc.is_not(None))).all():
                c.execute(update(tenants).where(tenants.c.id == r[0]).values(dek_enc=self.cipher.rotate(r[1])))
                n += 1
        return n

    def ping(self) -> bool:
        with self.engine.connect() as c:
            c.execute(select(1))
        return True

    # ------------------------------------------------------------------ tenants y API keys
    def ensure_tenant(self, tenant_id: str, name: str) -> None:
        with self.engine.begin() as c:
            if not c.execute(select(tenants.c.id).where(tenants.c.id == tenant_id)).first():
                c.execute(insert(tenants).values(id=tenant_id, name=name, created_at=time.time()))

    def create_tenant(self, name: str) -> str:
        tenant_id = "t_" + secrets.token_hex(8)
        with self.engine.begin() as c:
            c.execute(insert(tenants).values(id=tenant_id, name=name.strip()[:200] or tenant_id,
                                             created_at=time.time(),
                                             dek_enc=self.cipher.encrypt({"k": new_data_key()})))
        return tenant_id

    def get_tenant(self, tenant_id: str) -> dict[str, Any] | None:
        with self.engine.connect() as c:
            row = c.execute(select(tenants.c.id, tenants.c.name, tenants.c.created_at, tenants.c.disabled_at)
                            .where(tenants.c.id == tenant_id)).mappings().first()
        return dict(row) if row else None

    def list_tenants(self) -> list[dict[str, Any]]:
        with self.engine.connect() as c:
            rows = c.execute(select(tenants.c.id, tenants.c.name, tenants.c.created_at, tenants.c.disabled_at)
                             .order_by(tenants.c.created_at)).mappings().all()
        return [dict(r) for r in rows]

    def set_tenant_disabled(self, tenant_id: str, disabled: bool) -> None:
        with self.engine.begin() as c:
            c.execute(update(tenants).where(tenants.c.id == tenant_id)
                      .values(disabled_at=time.time() if disabled else None))

    # ------------------------------------------------------------------ usuarios
    _USER_COLS = (users.c.id, users.c.tenant_id, users.c.username, users.c.email, users.c.is_admin,
                  users.c.password_changed_at, users.c.created_at, users.c.last_login_at, users.c.disabled_at)

    def count_users(self) -> int:
        with self.engine.connect() as c:
            return int(c.execute(select(func.count()).select_from(users)).scalar_one())

    def create_user(self, tenant_id: str, username: str, email: str, password: str, is_admin: bool = False) -> int:
        now = time.time()
        with self.engine.begin() as c:
            r = c.execute(insert(users).values(
                tenant_id=tenant_id, username=username.strip().lower(), email=email.strip().lower(),
                password_hash=hash_password(password), is_admin=is_admin, password_changed_at=now, created_at=now))
            return int(r.inserted_primary_key[0])

    def username_taken(self, username: str) -> bool:
        with self.engine.connect() as c:
            return c.execute(select(users.c.id).where(users.c.username == username.strip().lower())).first() is not None

    def get_user(self, user_id: int) -> dict[str, Any] | None:
        with self.engine.connect() as c:
            row = c.execute(select(*self._USER_COLS, tenants.c.name.label("tenant_name"),
                                   tenants.c.disabled_at.label("tenant_disabled_at"))
                            .join(tenants, tenants.c.id == users.c.tenant_id)
                            .where(users.c.id == int(user_id))).mappings().first()
        return dict(row) if row else None

    def find_user(self, login: str) -> dict[str, Any] | None:
        """Por usuario o por email (si el email es de una sola cuenta)."""
        login = login.strip().lower()
        with self.engine.connect() as c:
            row = c.execute(select(users.c.id).where(users.c.username == login)).first()
            if not row and "@" in login:
                rows = c.execute(select(users.c.id).where(users.c.email == login)).all()
                row = rows[0] if len(rows) == 1 else None
        return self.get_user(row[0]) if row else None

    def users_by_email(self, email: str) -> list[dict[str, Any]]:
        with self.engine.connect() as c:
            ids = [r[0] for r in c.execute(select(users.c.id).where(users.c.email == email.strip().lower())).all()]
        return [u for u in (self.get_user(i) for i in ids) if u]

    def authenticate(self, login: str, password: str) -> dict[str, Any] | None:
        user = self.find_user(login)
        with self.engine.connect() as c:
            stored = c.execute(select(users.c.password_hash).where(users.c.id == user["id"])).scalar_one() \
                if user else None
        ok = verify_password(password, stored)   # corre scrypt aunque el usuario no exista
        if not ok or not user or user["disabled_at"] or user["tenant_disabled_at"]:
            return None
        with self.engine.begin() as c:
            c.execute(update(users).where(users.c.id == user["id"]).values(last_login_at=time.time()))
        return user

    def list_users(self) -> list[dict[str, Any]]:
        with self.engine.connect() as c:
            rows = c.execute(select(*self._USER_COLS, tenants.c.name.label("tenant_name"),
                                    tenants.c.disabled_at.label("tenant_disabled_at"))
                             .join(tenants, tenants.c.id == users.c.tenant_id)
                             .order_by(tenants.c.created_at, users.c.id)).mappings().all()
        return [dict(r) for r in rows]

    def set_password(self, user_id: int, password: str) -> None:
        with self.engine.begin() as c:
            c.execute(update(users).where(users.c.id == int(user_id))
                      .values(password_hash=hash_password(password), password_changed_at=time.time()))
            c.execute(delete(password_resets).where(password_resets.c.user_id == int(user_id)))

    def check_password(self, user_id: int, password: str) -> bool:
        with self.engine.connect() as c:
            stored = c.execute(select(users.c.password_hash).where(users.c.id == int(user_id))).scalar()
        return verify_password(password, stored)

    def set_email(self, user_id: int, email: str) -> None:
        with self.engine.begin() as c:
            c.execute(update(users).where(users.c.id == int(user_id)).values(email=email.strip().lower()))

    def set_user_disabled(self, user_id: int, disabled: bool) -> None:
        with self.engine.begin() as c:
            # deshabilitar también cambia password_changed_at: invalida las sesiones abiertas
            values = dict(disabled_at=time.time(), password_changed_at=time.time()) if disabled \
                else dict(disabled_at=None)
            c.execute(update(users).where(users.c.id == int(user_id)).values(**values))

    def count_admins(self) -> int:
        with self.engine.connect() as c:
            return int(c.execute(select(func.count()).select_from(users).where(and_(
                users.c.is_admin.is_(True), users.c.disabled_at.is_(None)))).scalar_one())

    # ------------------------------------------------------------------ recuperación de contraseña
    def create_password_reset(self, user_id: int, ttl: int = RESET_TTL_SECONDS) -> str:
        token, now = new_token(), time.time()
        with self.engine.begin() as c:
            c.execute(delete(password_resets).where(password_resets.c.expires_at < now))
            c.execute(insert(password_resets).values(token_hash=hash_token(token), user_id=int(user_id),
                                                     created_at=now, expires_at=now + ttl))
        return token

    def recent_resets(self, user_id: int, window: int) -> int:
        with self.engine.connect() as c:
            return int(c.execute(select(func.count()).select_from(password_resets).where(and_(
                password_resets.c.user_id == int(user_id),
                password_resets.c.created_at > time.time() - window))).scalar_one())

    def peek_password_reset(self, token: str) -> dict[str, Any] | None:
        with self.engine.connect() as c:
            row = c.execute(select(password_resets).where(password_resets.c.token_hash == hash_token(token))
                            ).mappings().first()
        if not row or row["used_at"] or row["expires_at"] < time.time():
            return None
        user = self.get_user(row["user_id"])
        return user if user and not user["disabled_at"] and not user["tenant_disabled_at"] else None

    def consume_password_reset(self, token: str, new_password: str) -> dict[str, Any] | None:
        """Cambia la contraseña con un token válido (un solo uso). Devuelve el usuario o None."""
        user = self.peek_password_reset(token)
        if not user:
            return None
        with self.engine.begin() as c:
            r = c.execute(update(password_resets).where(and_(password_resets.c.token_hash == hash_token(token),
                                                              password_resets.c.used_at.is_(None)))
                          .values(used_at=time.time()))
            if r.rowcount != 1:
                return None
        self.set_password(user["id"], new_password)
        return user

    def ensure_api_key(self, tenant_id: str, name: str, key: str) -> None:
        """Siembra una API key conocida (p. ej. LINKHUB_API_KEY del .env) si todavía no está."""
        h = hash_api_key(key)
        with self.engine.begin() as c:
            if not c.execute(select(api_keys.c.id).where(api_keys.c.key_hash == h)).first():
                c.execute(insert(api_keys).values(tenant_id=tenant_id, name=name, prefix=key[:8], key_hash=h,
                                                  created_at=time.time()))

    def add_api_key(self, tenant_id: str, name: str, key: str) -> int:
        with self.engine.begin() as c:
            r = c.execute(insert(api_keys).values(tenant_id=tenant_id, name=name, prefix=key[:8],
                                                  key_hash=hash_api_key(key), created_at=time.time()))
            return int(r.inserted_primary_key[0])

    def resolve_api_key(self, key: str) -> dict[str, Any] | None:
        with self.engine.connect() as c:
            row = c.execute(select(api_keys).join(tenants, tenants.c.id == api_keys.c.tenant_id)
                            .where(and_(api_keys.c.key_hash == hash_api_key(key), api_keys.c.revoked_at.is_(None),
                                        tenants.c.disabled_at.is_(None)))).mappings().first()
        return dict(row) if row else None

    def touch_api_key(self, key_id: int) -> None:
        with self.engine.begin() as c:
            c.execute(update(api_keys).where(api_keys.c.id == key_id).values(last_used_at=time.time()))

    def list_api_keys(self, tenant_id: str) -> list[dict[str, Any]]:
        with self.engine.connect() as c:
            rows = c.execute(select(api_keys.c.id, api_keys.c.name, api_keys.c.prefix, api_keys.c.created_at,
                                    api_keys.c.last_used_at, api_keys.c.revoked_at)
                             .where(api_keys.c.tenant_id == tenant_id).order_by(api_keys.c.id)).mappings().all()
        return [dict(r) for r in rows]

    def revoke_api_key(self, tenant_id: str, key_id: int) -> bool:
        with self.engine.begin() as c:
            r = c.execute(update(api_keys).where(and_(api_keys.c.id == key_id, api_keys.c.tenant_id == tenant_id,
                                                      api_keys.c.revoked_at.is_(None)))
                          .values(revoked_at=time.time()))
            return r.rowcount > 0

    # ------------------------------------------------------------------ configuración clave/valor (no secreta)
    def get_setting(self, tenant_id: str, key: str) -> str | None:
        with self.engine.connect() as c:
            row = c.execute(select(app_settings.c.value).where(and_(app_settings.c.tenant_id == tenant_id,
                                                                    app_settings.c.key == key))).first()
        return row[0] if row else None

    def set_setting(self, tenant_id: str, key: str, value: str | None) -> None:
        where = and_(app_settings.c.tenant_id == tenant_id, app_settings.c.key == key)
        with self.engine.begin() as c:
            if value is None:
                c.execute(delete(app_settings).where(where))
            elif c.execute(update(app_settings).where(where).values(value=value, updated_at=time.time())).rowcount == 0:
                c.execute(insert(app_settings).values(tenant_id=tenant_id, key=key, value=value, updated_at=time.time()))

    # ------------------------------------------------------------------ apps OAuth por proveedor
    def set_provider_app(self, tenant_id: str, provider: str, client_id: str, client_secret: str,
                         extra: dict[str, str] | None = None) -> None:
        values = dict(client_id=client_id, client_secret_enc=self._enc(tenant_id, {"s": client_secret, "f": extra or {}}),
                      updated_at=time.time())
        with self.engine.begin() as c:
            r = c.execute(update(provider_apps).where(and_(provider_apps.c.tenant_id == tenant_id,
                                                           provider_apps.c.provider == provider)).values(**values))
            if r.rowcount == 0:
                c.execute(insert(provider_apps).values(tenant_id=tenant_id, provider=provider, **values))

    def get_provider_app(self, tenant_id: str, provider: str) -> tuple[str, str] | None:
        with self.engine.connect() as c:
            row = c.execute(select(provider_apps).where(and_(provider_apps.c.tenant_id == tenant_id,
                                                             provider_apps.c.provider == provider))).mappings().first()
        if not row:
            return None
        return row["client_id"], self._dec(tenant_id, row["client_secret_enc"])["s"]

    def get_provider_fields(self, tenant_id: str, provider: str) -> dict[str, str] | None:
        """client_id, client_secret y los campos extra del proveedor (todo descifrado)."""
        with self.engine.connect() as c:
            row = c.execute(select(provider_apps).where(and_(provider_apps.c.tenant_id == tenant_id,
                                                             provider_apps.c.provider == provider))).mappings().first()
        if not row:
            return None
        data = self._dec(tenant_id, row["client_secret_enc"])
        return {"client_id": row["client_id"], "client_secret": data.get("s", ""), **(data.get("f") or {})}

    def list_provider_apps(self, tenant_id: str) -> dict[str, str]:
        with self.engine.connect() as c:
            rows = c.execute(select(provider_apps.c.provider, provider_apps.c.client_id)
                             .where(provider_apps.c.tenant_id == tenant_id)).all()
        return {r[0]: r[1] for r in rows}

    def delete_provider_app(self, tenant_id: str, provider: str) -> bool:
        with self.engine.begin() as c:
            return c.execute(delete(provider_apps).where(and_(provider_apps.c.tenant_id == tenant_id,
                                                              provider_apps.c.provider == provider))).rowcount > 0

    # ------------------------------------------------------------------ conexiones
    def add_connection(self, tenant_id: str, integration: str, credentials: dict[str, Any],
                       label: str | None = None) -> int:
        now = time.time()
        enc = self._enc(tenant_id, credentials)   # antes de abrir la transacción (puede crear la clave del tenant)
        with self.engine.begin() as c:
            # La nueva conexión pasa a ser la predeterminada de esa integración.
            c.execute(update(connections).where(and_(connections.c.tenant_id == tenant_id,
                                                     connections.c.integration == integration))
                      .values(is_default=False))
            r = c.execute(insert(connections).values(
                tenant_id=tenant_id, integration=integration, label=label,
                credentials_enc=enc, is_default=True, status="healthy",
                created_at=now, updated_at=now))
            return int(r.inserted_primary_key[0])

    def _conn_where(self, tenant_id: str, connection_id: int):
        return and_(connections.c.tenant_id == tenant_id, connections.c.id == int(connection_id))

    def update_credentials(self, tenant_id: str, connection_id: int, credentials: dict[str, Any]) -> None:
        enc = self._enc(tenant_id, credentials)
        with self.engine.begin() as c:
            c.execute(update(connections).where(self._conn_where(tenant_id, connection_id))
                      .values(credentials_enc=enc, updated_at=time.time()))

    def set_health(self, tenant_id: str, connection_id: int, status: str, reason: str | None = None) -> None:
        with self.engine.begin() as c:
            c.execute(update(connections).where(self._conn_where(tenant_id, connection_id))
                      .values(status=status, health_reason=reason, updated_at=time.time()))

    def set_default(self, tenant_id: str, connection_id: int) -> bool:
        with self.engine.begin() as c:
            row = c.execute(select(connections.c.integration)
                            .where(self._conn_where(tenant_id, connection_id))).first()
            if not row:
                return False
            c.execute(update(connections).where(and_(connections.c.tenant_id == tenant_id,
                                                     connections.c.integration == row[0]))
                      .values(is_default=connections.c.id == int(connection_id)))
            return True

    def list_connections(self, tenant_id: str, integration: str | None = None) -> list[dict[str, Any]]:
        q = select(connections).where(connections.c.tenant_id == tenant_id)
        if integration:
            q = q.where(connections.c.integration == integration).order_by(connections.c.is_default.desc(),
                                                                          connections.c.id)
        else:
            q = q.order_by(connections.c.integration, connections.c.id)
        with self.engine.connect() as c:
            return [self._public_conn(r) for r in c.execute(q).mappings().all()]

    def connection_summary(self, tenant_id: str) -> dict[str, dict[str, Any]]:
        """Estado de la conexión predeterminada de cada integración, en una sola query (para el panel)."""
        out: dict[str, dict[str, Any]] = {}
        for conn in self.list_connections(tenant_id):
            cur = out.get(conn["integration"])
            if cur is None or (conn["is_default"] and not cur["is_default"]):
                out[conn["integration"]] = {**conn, "count": (cur or {}).get("count", 0) + 1}
            else:
                cur["count"] += 1
        return out

    def get_connection(self, tenant_id: str, integration: str,
                       connection_id: int | None = None) -> dict[str, Any] | None:
        q = select(connections).where(and_(connections.c.tenant_id == tenant_id,
                                           connections.c.integration == integration))
        if connection_id is not None:
            q = q.where(connections.c.id == int(connection_id))
        else:
            q = q.order_by(connections.c.is_default.desc(), connections.c.id.desc()).limit(1)
        with self.engine.connect() as c:
            row = c.execute(q).mappings().first()
        if not row:
            return None
        conn = self._public_conn(row)
        conn["credentials"] = self._dec(tenant_id, row["credentials_enc"])
        return conn

    def delete_connection(self, tenant_id: str, connection_id: int) -> bool:
        with self.engine.begin() as c:
            return c.execute(delete(connections).where(self._conn_where(tenant_id, connection_id))).rowcount > 0

    @staticmethod
    def _public_conn(row: Any) -> dict[str, Any]:
        return {
            "id": row["id"],
            "integration": row["integration"],
            "label": row["label"],
            "is_default": bool(row["is_default"]),
            "status": row["status"],
            "health_reason": row["health_reason"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    # ------------------------------------------------------------------ estados OAuth (anti-CSRF, un solo uso)
    def new_oauth_state(self, tenant_id: str, integration: str, code_verifier: str | None = None,
                        return_to: str | None = None) -> str:
        state = secrets.token_urlsafe(24)
        now = time.time()
        with self.engine.begin() as c:
            c.execute(delete(oauth_states).where(oauth_states.c.created_at < now - STATE_TTL_SECONDS))
            c.execute(insert(oauth_states).values(state=state, tenant_id=tenant_id, integration=integration,
                                                  code_verifier=code_verifier, created_at=now,
                                                  return_to=return_to))
        return state

    def peek_oauth_state(self, state: str) -> dict[str, Any] | None:
        """Lee un state sin consumirlo (para saber a qué integración y tenant registrar un error)."""
        with self.engine.connect() as c:
            row = c.execute(select(oauth_states).where(oauth_states.c.state == state)).mappings().first()
        return ({"tenant_id": row["tenant_id"], "integration": row["integration"], "return_to": row["return_to"]}
                if row else None)

    def pop_oauth_state(self, state: str) -> dict[str, Any] | None:
        with self.engine.begin() as c:
            row = c.execute(select(oauth_states).where(oauth_states.c.state == state)).mappings().first()
            if not row:
                return None
            # DELETE condicional: si dos réplicas reciben el mismo callback, solo una lo consume.
            if c.execute(delete(oauth_states).where(oauth_states.c.state == state)).rowcount == 0:
                return None
        if row["created_at"] < time.time() - STATE_TTL_SECONDS:
            return None
        return {"tenant_id": row["tenant_id"], "integration": row["integration"],
                "code_verifier": row["code_verifier"], "return_to": row["return_to"]}

    # ------------------------------------------------------------------ último evento OAuth (diagnóstico)
    def set_event(self, tenant_id: str, integration: str, kind: str, message: str) -> None:
        values = dict(kind=kind[:64], message=message[:2000], at=time.time())
        where = and_(integration_events.c.tenant_id == tenant_id, integration_events.c.integration == integration)
        with self.engine.begin() as c:
            if c.execute(update(integration_events).where(where).values(**values)).rowcount == 0:
                c.execute(insert(integration_events).values(tenant_id=tenant_id, integration=integration, **values))

    def get_event(self, tenant_id: str, integration: str) -> dict[str, Any] | None:
        with self.engine.connect() as c:
            row = c.execute(select(integration_events.c.kind, integration_events.c.message, integration_events.c.at)
                            .where(and_(integration_events.c.tenant_id == tenant_id,
                                        integration_events.c.integration == integration))).mappings().first()
        return dict(row) if row else None

    # ------------------------------------------------------------------ ejecuciones
    def find_execution_by_idempotency(self, tenant_id: str, integration: str, action: str,
                                      key: str) -> dict[str, Any] | None:
        with self.engine.connect() as c:
            row = c.execute(select(executions).where(and_(
                executions.c.tenant_id == tenant_id, executions.c.integration == integration,
                executions.c.action == action, executions.c.idempotency_key == key))).mappings().first()
        return self._exec_row(row) if row else None

    def start_execution(self, tenant_id: str, integration: str, action: str, connection_id: int | None,
                        payload: dict[str, Any], idempotency_key: str | None) -> str:
        exec_id = str(uuid.uuid4())
        values = dict(id=exec_id, tenant_id=tenant_id, integration=integration, action=action,
                      connection_id=connection_id, idempotency_key=idempotency_key, status="running",
                      input_json=json.dumps(payload, default=str), started_at=time.time())
        try:
            with self.engine.begin() as c:
                c.execute(insert(executions).values(**values))
        except IntegrityError:
            # Reintento con la misma idempotency_key tras un fallo: se reutiliza la fila.
            with self.engine.begin() as c:
                c.execute(delete(executions).where(and_(
                    executions.c.tenant_id == tenant_id, executions.c.integration == integration,
                    executions.c.action == action, executions.c.idempotency_key == idempotency_key,
                    executions.c.status != "succeeded")))
                c.execute(insert(executions).values(**values))
        return exec_id

    def finish_execution(self, exec_id: str, status: str, output: Any = None, error: str | None = None) -> None:
        with self.engine.begin() as c:
            c.execute(update(executions).where(executions.c.id == exec_id).values(
                status=status, output_json=json.dumps(output, default=str) if output is not None else None,
                error=error, finished_at=time.time()))

    def get_execution(self, tenant_id: str, exec_id: str) -> dict[str, Any] | None:
        with self.engine.connect() as c:
            row = c.execute(select(executions).where(and_(executions.c.tenant_id == tenant_id,
                                                          executions.c.id == exec_id))).mappings().first()
        return self._exec_row(row) if row else None

    def recent_executions(self, tenant_id: str, limit: int = 50, integration: str | None = None,
                          status: str | None = None) -> list[dict[str, Any]]:
        q = select(executions).where(executions.c.tenant_id == tenant_id)
        if integration:
            q = q.where(executions.c.integration == integration)
        if status:
            q = q.where(executions.c.status == status)
        with self.engine.connect() as c:
            rows = c.execute(q.order_by(executions.c.started_at.desc()).limit(limit)).mappings().all()
        return [self._exec_row(r) for r in rows]

    def execution_stats(self, tenant_id: str, since: float) -> dict[str, int]:
        with self.engine.connect() as c:
            rows = c.execute(select(executions.c.status, func.count()).where(and_(
                executions.c.tenant_id == tenant_id, executions.c.started_at >= since))
                .group_by(executions.c.status)).all()
        return {r[0]: int(r[1]) for r in rows}

    def purge_executions(self, older_than: float) -> int:
        with self.engine.begin() as c:
            return c.execute(delete(executions).where(executions.c.started_at < older_than)).rowcount

    @staticmethod
    def _exec_row(row: Any) -> dict[str, Any]:
        return {
            "execution_id": row["id"],
            "integration_id": row["integration"],
            "action_id": row["action"],
            "connection_id": row["connection_id"],
            "status": row["status"],
            "input": json.loads(row["input_json"]) if row["input_json"] else None,
            "output": json.loads(row["output_json"]) if row["output_json"] else None,
            "error": row["error"],
            "started_at": row["started_at"],
            "finished_at": row["finished_at"],
        }

    # ------------------------------------------------------------------ throttle de login (compartido entre réplicas)
    def login_failures(self, ip: str, window: int) -> int:
        with self.engine.connect() as c:
            return int(c.execute(select(func.count()).select_from(login_attempts).where(and_(
                login_attempts.c.ip == ip, login_attempts.c.at > time.time() - window))).scalar_one())

    def record_login_failure(self, ip: str, window: int) -> None:
        now = time.time()
        with self.engine.begin() as c:
            # limpia lo viejo (hay contadores de 5 min y de 1 h en la misma tabla)
            c.execute(delete(login_attempts).where(login_attempts.c.at < now - max(window, 86400)))
            c.execute(insert(login_attempts).values(ip=ip, at=now))

    def clear_login_failures(self, ip: str) -> None:
        with self.engine.begin() as c:
            c.execute(delete(login_attempts).where(login_attempts.c.ip == ip))
