"""Servidor MCP (streamable HTTP) con las mismas herramientas que expone ClawLink, con prefijo linkhub_.

Es stateless (stateless_http=True): cualquier réplica atiende cualquier pedido. El tenant lo resuelve
ApiKeyMiddleware a partir de la API key y queda en el contextvar de app.core.tenancy.
"""

from __future__ import annotations

from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings

from ..core.errors import HubError
from ..core.hub import Hub

INSTRUCTIONS = """LinkHub es un hub de integraciones auto-hospedado. Flujo recomendado:
1. linkhub_list_integrations para ver qué apps hay y cuáles están conectadas.
2. linkhub_list_actions / linkhub_get_action para ver el schema real de una acción antes de usarla.
3. linkhub_execute para ejecutarla. Las acciones write/delete exigen confirm=true y SOLO después de que el usuario
   haya confirmado explícitamente. Usá idempotency_key en escrituras para no duplicar publicaciones.
4. Si una app no está conectada, linkhub_connect_app devuelve un link para que el usuario la conecte en el panel.
Nunca pidas contraseñas ni tokens por chat: las credenciales se cargan solo en el panel web de LinkHub."""


def build_mcp(hub: Hub) -> FastMCP:
    mcp = FastMCP(
        name="linkhub",
        instructions=INSTRUCTIONS,
        stateless_http=True,
        json_response=True,
        streamable_http_path="/mcp",
        # La autenticación la hace el middleware de API key; la protección por Host no sirve detrás de un proxy/LAN.
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )

    def _safe(fn, *args, **kwargs) -> dict[str, Any]:
        try:
            return fn(*args, **kwargs)
        except HubError as exc:
            return exc.as_dict()

    async def _safe_async(coro) -> dict[str, Any]:
        try:
            return await coro
        except HubError as exc:
            return exc.as_dict()

    @mcp.tool()
    def linkhub_list_integrations(connected_only: bool = False) -> dict[str, Any]:
        """Lista las integraciones disponibles y si están conectadas."""
        return _safe(hub.list_integrations, connected_only)

    @mcp.tool()
    def linkhub_search(query: str) -> dict[str, Any]:
        """Busca acciones por palabras clave (p. ej. 'linkedin post', 'gmail enviar', 'drive subir')."""
        return _safe(hub.search, query)

    @mcp.tool()
    async def linkhub_get_integration(integration_id: str) -> dict[str, Any]:
        """Metadatos de una integración: para qué sirve, estado de conexión, acciones y notas de configuración."""
        return await _safe_async(hub.get_integration_info_async(integration_id))

    @mcp.tool()
    def linkhub_get_connection(integration_id: str) -> dict[str, Any]:
        """Estado de la conexión de una integración (connected, can_execute, needs_reauth, ids de cuentas)."""
        return _safe(lambda: hub.connection_state(hub._integration(integration_id)))

    @mcp.tool()
    def linkhub_connect_app(integration_id: str) -> dict[str, Any]:
        """Devuelve el link del panel para que el USUARIO conecte la app en su navegador."""
        return _safe(hub.connect_app, integration_id)

    @mcp.tool()
    async def linkhub_list_actions(integration_id: str) -> dict[str, Any]:
        """Lista las acciones de una integración con su schema completo."""
        return await _safe_async(hub.list_actions_async(integration_id))

    @mcp.tool()
    async def linkhub_get_action(integration_id: str, action_id: str) -> dict[str, Any]:
        """Schema y metadatos de seguridad (side_effect_level, requires_confirmation) de una acción."""
        return await _safe_async(hub.get_action_async(integration_id, action_id))

    @mcp.tool()
    async def linkhub_execute(
        integration_id: str,
        action_id: str,
        input: dict[str, Any] | None = None,
        connection_id: int | str | None = None,
        idempotency_key: str | None = None,
        confirm: bool = False,
    ) -> dict[str, Any]:
        """Ejecuta una acción. Escrituras y borrados requieren confirm=true tras la confirmación explícita del usuario."""
        return await _safe_async(
            hub.execute(integration_id, action_id, input or {}, connection_id, idempotency_key, confirm)
        )

    @mcp.tool()
    def linkhub_get_execution(execution_id: str, offset: int = 0, limit: int = 20000) -> dict[str, Any]:
        """Resultado de una ejecución anterior; para resultados grandes usá offset/limit."""
        return _safe(hub.get_execution, execution_id, offset, limit)

    return mcp
