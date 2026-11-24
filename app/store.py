"""Persistencia en SQLite. Las credenciales se guardan cifradas con Fernet (AES-128-CBC + HMAC)."""

from __future__ import annotations

import json
import secrets
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

SCHEMA = """
CREATE TABLE IF NOT EXISTS oauth_apps (
    integration TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    client_secret_enc TEXT NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS connections (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    integration TEXT NOT NULL,
    label TEXT,
    credentials_enc TEXT NOT NULL,
    is_default INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'healthy',
    health_reason TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS oauth_states (
    state TEXT PRIMARY KEY,
    integration TEXT NOT NULL,
    code_verifier TEXT,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS executions (
    id TEXT PRIMARY KEY,
    integration TEXT NOT NULL,
    action TEXT NOT NULL,
    connection_id INTEGER,
    idempotency_key TEXT,
    status TEXT NOT NULL,
    input_json TEXT,
    output_json TEXT,
    error TEXT,
    started_at REAL NOT NULL,
    finished_at REAL
);
CREATE TABLE IF NOT EXISTS integration_events (
    integration TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    message TEXT NOT NULL,
    at REAL NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_exec_idem
    ON executions(integration, action, idempotency_key) WHERE idempotency_key IS NOT NULL;
"""

STATE_TTL_SECONDS = 600


class Store:
    def __init__(self, db_path: Path, secret_key: str):
        self._fernet = Fernet(secret_key.encode())
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(db_path), check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)
        self._db.commit()

    # ---------- cifrado ----------
    def encrypt(self, data: dict[str, Any]) -> str:
        return self._fernet.encrypt(json.dumps(data).encode()).decode()

    def decrypt(self, token: str) -> dict[str, Any]:
        try:
            return json.loads(self._fernet.decrypt(token.encode()))
        except InvalidToken as exc:  # clave cambiada o dato corrupto
            raise RuntimeError("No se pudieron descifrar las credenciales (¿cambió LINKHUB_SECRET_KEY?)") from exc

    def _exec(self, sql: str, args: tuple = ()) -> sqlite3.Cursor:
        with self._lock:
            cur = self._db.execute(sql, args)
            self._db.commit()
            return cur

    # ---------- apps OAuth (client_id / client_secret propios) ----------
    def set_oauth_app(self, integration: str, client_id: str, client_secret: str) -> None:
        self._exec(
            "INSERT INTO oauth_apps(integration, client_id, client_secret_enc, updated_at) VALUES(?,?,?,?) "
            "ON CONFLICT(integration) DO UPDATE SET client_id=excluded.client_id, "
            "client_secret_enc=excluded.client_secret_enc, updated_at=excluded.updated_at",
            (integration, client_id, self.encrypt({"s": client_secret}), time.time()),
        )

    def get_oauth_app(self, integration: str) -> tuple[str, str] | None:
        row = self._exec("SELECT * FROM oauth_apps WHERE integration=?", (integration,)).fetchone()
        if not row:
            return None
        return row["client_id"], self.decrypt(row["client_secret_enc"])["s"]

    # ---------- conexiones ----------
    def add_connection(self, integration: str, credentials: dict[str, Any], label: str | None = None) -> int:
        now = time.time()
        # La nueva conexión pasa a ser la predeterminada de esa integración.
        self._exec("UPDATE connections SET is_default=0 WHERE integration=?", (integration,))
        cur = self._exec(
            "INSERT INTO connections(integration, label, credentials_enc, is_default, status, created_at, updated_at) "
            "VALUES(?,?,?,1,'healthy',?,?)",
            (integration, label, self.encrypt(credentials), now, now),
        )
        return int(cur.lastrowid)

    def update_credentials(self, connection_id: int, credentials: dict[str, Any]) -> None:
        self._exec(
            "UPDATE connections SET credentials_enc=?, updated_at=? WHERE id=?",
            (self.encrypt(credentials), time.time(), connection_id),
        )

    def set_health(self, connection_id: int, status: str, reason: str | None = None) -> None:
        self._exec(
            "UPDATE connections SET status=?, health_reason=?, updated_at=? WHERE id=?",
            (status, reason, time.time(), connection_id),
        )

    def list_connections(self, integration: str | None = None) -> list[dict[str, Any]]:
        if integration:
            rows = self._exec(
                "SELECT * FROM connections WHERE integration=? ORDER BY is_default DESC, id", (integration,)
            ).fetchall()
        else:
            rows = self._exec("SELECT * FROM connections ORDER BY integration, id").fetchall()
        return [self._public_conn(r) for r in rows]

    def get_connection(self, integration: str, connection_id: int | None = None) -> dict[str, Any] | None:
        if connection_id is not None:
            row = self._exec(
                "SELECT * FROM connections WHERE integration=? AND id=?", (integration, int(connection_id))
            ).fetchone()
        else:
            row = self._exec(
                "SELECT * FROM connections WHERE integration=? ORDER BY is_default DESC, id DESC LIMIT 1",
                (integration,),
            ).fetchone()
        if not row:
            return None
        conn = self._public_conn(row)
        conn["credentials"] = self.decrypt(row["credentials_enc"])
        return conn

    def delete_connection(self, connection_id: int) -> bool:
        return self._exec("DELETE FROM connections WHERE id=?", (connection_id,)).rowcount > 0

    @staticmethod
    def _public_conn(row: sqlite3.Row) -> dict[str, Any]:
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

    # ---------- estados OAuth (anti-CSRF) ----------
    def new_oauth_state(self, integration: str, code_verifier: str | None = None) -> str:
        state = secrets.token_urlsafe(24)
        self._exec("DELETE FROM oauth_states WHERE created_at < ?", (time.time() - STATE_TTL_SECONDS,))
        self._exec(
            "INSERT INTO oauth_states(state, integration, code_verifier, created_at) VALUES(?,?,?,?)",
            (state, integration, code_verifier, time.time()),
        )
        return state

    def pop_oauth_state(self, state: str) -> dict[str, Any] | None:
        row = self._exec("SELECT * FROM oauth_states WHERE state=?", (state,)).fetchone()
        if not row:
            return None
        self._exec("DELETE FROM oauth_states WHERE state=?", (state,))
        if row["created_at"] < time.time() - STATE_TTL_SECONDS:
            return None
        return {"integration": row["integration"], "code_verifier": row["code_verifier"]}

    # ---------- último evento OAuth por integración (diagnóstico) ----------
    def set_event(self, integration: str, kind: str, message: str) -> None:
        self._exec(
            "INSERT INTO integration_events(integration, kind, message, at) VALUES(?,?,?,?) "
            "ON CONFLICT(integration) DO UPDATE SET kind=excluded.kind, message=excluded.message, at=excluded.at",
            (integration, kind, message[:2000], time.time()),
        )

    def get_event(self, integration: str) -> dict[str, Any] | None:
        row = self._exec("SELECT * FROM integration_events WHERE integration=?", (integration,)).fetchone()
        return {"kind": row["kind"], "message": row["message"], "at": row["at"]} if row else None

    # ---------- ejecuciones ----------
    def find_execution_by_idempotency(self, integration: str, action: str, key: str) -> dict[str, Any] | None:
        row = self._exec(
            "SELECT * FROM executions WHERE integration=? AND action=? AND idempotency_key=?",
            (integration, action, key),
        ).fetchone()
        return self._exec_row(row) if row else None

    def start_execution(self, integration: str, action: str, connection_id: int | None,
                        payload: dict[str, Any], idempotency_key: str | None) -> str:
        exec_id = str(uuid.uuid4())
        self._exec(
            "INSERT INTO executions(id, integration, action, connection_id, idempotency_key, status, input_json, started_at) "
            "VALUES(?,?,?,?,?,'running',?,?)",
            (exec_id, integration, action, connection_id, idempotency_key, json.dumps(payload), time.time()),
        )
        return exec_id

    def finish_execution(self, exec_id: str, status: str, output: Any = None, error: str | None = None) -> None:
        self._exec(
            "UPDATE executions SET status=?, output_json=?, error=?, finished_at=? WHERE id=?",
            (status, json.dumps(output) if output is not None else None, error, time.time(), exec_id),
        )

    def get_execution(self, exec_id: str) -> dict[str, Any] | None:
        row = self._exec("SELECT * FROM executions WHERE id=?", (exec_id,)).fetchone()
        return self._exec_row(row) if row else None

    def recent_executions(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._exec("SELECT * FROM executions ORDER BY started_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._exec_row(r) for r in rows]

    @staticmethod
    def _exec_row(row: sqlite3.Row) -> dict[str, Any]:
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
