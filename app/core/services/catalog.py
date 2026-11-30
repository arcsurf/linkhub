"""Catálogo: qué integraciones hay, su estado de conexión y sus acciones."""

from __future__ import annotations

import time
from typing import Any

from ...sdk import CATEGORY_LABELS, Integration
from ..config import Settings
from ..db.repositories import Repository
from ..errors import HubError
from ..registry import Registry
from ..tenancy import current_tenant
from .provider_apps import ProviderApps


class CatalogService:
    def __init__(self, settings: Settings, registry: Registry, repo: Repository, apps: ProviderApps):
        self.settings, self.registry, self.repo, self.apps = settings, registry, repo, apps
        self.composio: Any = None  # ComposioService (lo asigna Hub)

    def integration(self, integration_id: str) -> Integration:
        integ = self.registry.get(integration_id)
        if not integ:
            raise HubError("unknown_integration", f"No existe la integración '{integration_id}'",
                           available=sorted(self.registry.integrations))
        return integ

    def app_ready(self, integ: Integration, configured: set[str] | None = None) -> bool:
        """¿La plataforma tiene la app OAuth de este proveedor? (si no, no se puede conectar)."""
        if integ.auth_type not in ("oauth2", "app"):
            return True
        if self.composio is not None and self.composio.uses_composio(integ):
            return True
        return integ.provider in (configured if configured is not None else self.apps.configured())

    def token_expiry(self, integ: Integration, connection_id: int) -> dict[str, Any]:
        """Vencimiento del token de una conexión (sin exponer el token)."""
        conn = self.repo.get_connection(current_tenant(), integ.id, connection_id)
        creds = (conn or {}).get("credentials", {})
        exp = creds.get("expires_at")
        if not exp:
            return {"token_expires_at": None, "token_days_left": None, "auto_refresh": None}
        prov = self.registry.provider_for(integ)
        auto = bool(integ.refresh or (prov and prov.refresh) or creds.get("refresh_token"))
        return {"token_expires_at": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(exp)),
                "token_days_left": round((exp - time.time()) / 86400, 1), "auto_refresh": auto}

    def last_event(self, integ: Integration) -> dict[str, Any] | None:
        tenant = current_tenant()
        events = [e for e in (self.repo.get_event(tenant, integ.id),
                              self.repo.get_event(tenant, integ.provider) if integ.provider else None) if e]
        if not events:
            return None
        ev = max(events, key=lambda e: e["at"])
        return {**ev, "at_utc": time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ev["at"]))}

    def connection_state(self, integ: Integration) -> dict[str, Any]:
        if integ.auth_type == "none":
            return {"integration_id": integ.id, "connected": True, "state": "public", "account_label": None,
                    "can_execute": True, "needs_reauth": False, "health_reason": None, "last_oauth_event": None,
                    "connections": [], "note": "Datos públicos: no requiere conectar ninguna cuenta"}
        if integ.auth_type == "app":
            ready = self.app_ready(integ)
            return {"integration_id": integ.id, "connected": ready,
                    "state": "healthy" if ready else "needs_app_credentials", "account_label": None,
                    "can_execute": ready, "needs_reauth": False, "health_reason": None, "last_oauth_event": None,
                    "connections": [], "note": "Usa las credenciales configuradas en Configuración; no hay cuentas que conectar"}
        conns = self.repo.list_connections(current_tenant(), integ.id)
        default = conns[0] if conns else None
        return {
            "integration_id": integ.id,
            "connected": bool(default),
            "state": (default["status"] if default
                      else ("not_connected" if self.app_ready(integ) else "needs_app_credentials")),
            "account_label": default["label"] if default else None,
            "can_execute": bool(default and default["status"] == "healthy"),
            "needs_reauth": bool(default and default["status"] == "needs_reauth"),
            "health_reason": default["health_reason"] if default else None,
            "last_oauth_event": self.last_event(integ),
            "connections": [{"id": c["id"], "label": c["label"], "is_default": c["is_default"],
                             "status": c["status"], **self.token_expiry(integ, c["id"])} for c in conns],
        }

    def list_integrations(self, connected_only: bool = False) -> dict[str, Any]:
        tenant = current_tenant()
        summary = self.repo.connection_summary(tenant)
        apps = self.apps.configured()
        items = []
        for integ in self.registry.integrations.values():
            conn = summary.get(integ.id)
            public = integ.auth_type == "none"
            app_ok = integ.auth_type == "app" and self.app_ready(integ, apps)
            if connected_only and not conn and not public and not app_ok:
                continue
            state = ("public" if public else "healthy" if app_ok else conn["status"] if conn
                     else ("not_connected" if self.app_ready(integ, apps) else "needs_app_credentials"))
            items.append({**integ.summary(), "connected": bool(conn) or public or app_ok, "connection_state": state,
                          "account_label": conn["label"] if conn else None})
        # Apps del catálogo de Composio que ya tienen una cuenta conectada.
        for iid, conn in summary.items():
            if iid.startswith("cx_") and iid not in self.registry.integrations:
                integ = self.registry.get(iid)
                if integ:
                    items.append({**integ.summary(), "connected": True, "connection_state": conn["status"],
                                  "account_label": conn["label"], "via": "composio"})
        out: dict[str, Any] = {"items": items, "total": len(items)}
        if self.composio is not None and self.composio.enabled():
            out["composio_catalog"] = ("Hay más apps disponibles vía Composio: buscalas con linkhub_search "
                                       "(devuelve integration_id cx_<app>) y usá linkhub_list_actions con ese id.")
        return out

    def get_integration_info(self, integration_id: str) -> dict[str, Any]:
        integ = self.integration(integration_id)
        return {
            **integ.summary(),
            **{k: v for k, v in self.connection_state(integ).items() if k != "integration_id"},
            "setup_notes": integ.setup_notes,
            "actions": [a.summary() for a in integ.actions.values()],
        }

    def list_actions(self, integration_id: str) -> dict[str, Any]:
        integ = self.integration(integration_id)
        return {"integration_id": integ.id, "items": [a.full(integ.id) for a in integ.actions.values()],
                "total": len(integ.actions)}

    def get_action(self, integration_id: str, action_id: str) -> dict[str, Any]:
        integ = self.integration(integration_id)
        action = integ.actions.get(action_id)
        if not action:
            raise HubError("unknown_action", f"'{integration_id}' no tiene la acción '{action_id}'",
                           available=sorted(integ.actions))
        return action.full(integ.id)

    def search(self, query: str) -> dict[str, Any]:
        words = [w for w in (query or "").lower().split() if w]
        connected = set(self.repo.connection_summary(current_tenant()))
        hits = []
        for integ in self.registry.integrations.values():
            base = f"{integ.id} {integ.name} {' '.join(integ.keywords)}".lower()
            for a in integ.actions.values():
                text = f"{base} {a.id} {a.description}".lower()
                score = sum(w in text for w in words) + sum(w in base for w in words)
                if score:
                    hits.append((score, {"kind": "action", "integration_id": integ.id, **a.summary(),
                                         "connected": integ.id in connected or integ.auth_type == "none"}))
        catalog = getattr(self.registry.fallback, "__self__", None)
        if catalog is not None and words:
            for t in catalog.toolkits():
                text = f"{t['slug']} {t['name']} {t['description']} {' '.join(t['categories'])}".lower()
                score = sum(w in text for w in words)
                if score and catalog.available(t):
                    hits.append((score + 0.5, {"kind": "integration", "integration_id": f"cx_{t['slug']}",
                                               "name": t["name"], "description": t["description"][:200],
                                               "via": "composio", "requires_connection": not t["no_auth"],
                                               "connected": f"cx_{t['slug']}" in connected,
                                               "hint": "usá linkhub_list_actions con este integration_id"}))
        hits.sort(key=lambda x: -x[0])
        return {"items": [h for _, h in hits[:20]]}

    # ------------------------------------------------------------------ vista del panel
    def sections(self) -> list[dict[str, Any]]:
        """Tarjetas agrupadas por categoría, con estado, para la pantalla Conexiones."""
        tenant = current_tenant()
        summary = self.repo.connection_summary(tenant)
        apps = self.apps.configured()
        cards: dict[str, list[dict[str, Any]]] = {k: [] for k in CATEGORY_LABELS}
        for integ in self.registry.integrations.values():
            if integ.auth_type == "none":
                continue  # van en la pantalla "Datos públicos"
            conn = summary.get(integ.id)
            if integ.auth_type == "app":
                status = "healthy" if self.app_ready(integ, apps) else "needs_setup"
            else:
                status = conn["status"] if conn else ("ready" if self.app_ready(integ, apps) else "needs_setup")
            cards[integ.category].append({
                "id": integ.id, "name": integ.name, "description": integ.description, "color": integ.color,
                "icon": integ.id in self.registry.icons, "status": status, "available": True,
                "label": (conn["label"] if conn else ("Configured" if status == "healthy" and integ.auth_type == "app"
                                                      else None)), "count": conn["count"] if conn else 0,
                "label_is_status": not conn,  # "Configured" se traduce; el nombre de una cuenta, no
                "provider": integ.provider, "keywords": " ".join(integ.keywords),
            })
        for p in self.registry.planned:
            if p.category == "public":
                continue
            cards[p.category].append({"id": p.id, "name": p.name, "color": p.color, "icon": False,
                                      "status": "planned", "available": False, "description": "", "label_is_status": False,
                                      "label": None, "count": 0, "provider": None, "keywords": ""})
        out = []
        for key, label in CATEGORY_LABELS.items():
            items = sorted(cards[key], key=lambda c: (not c["available"], c["name"].lower()))
            if items:
                out.append({"id": key, "label": label, "items": items})
        return out

    def public_items(self) -> list[dict[str, Any]]:
        """Conectores de datos públicos (sin login) para la pantalla "Datos públicos"."""
        items = [{"id": i.id, "name": i.name, "description": i.description, "color": i.color,
                  "actions": len(i.actions), "keywords": " ".join(i.keywords), "available": True}
                 for i in self.registry.integrations.values() if i.auth_type == "none"]
        items += [{"id": p.id, "name": p.name, "description": "", "color": p.color, "actions": 0, "keywords": "",
                   "available": False} for p in self.registry.planned if p.category == "public"]
        return sorted(items, key=lambda c: (not c["available"], c["name"].lower()))
