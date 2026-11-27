from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="slack", name="Slack", description="Leer canales, buscar y enviar mensajes como vos",
    category="productivity", color="#4A154B", auth_type="oauth2", provider="slack", composio_toolkit="slack",
    scopes=["channels:read", "groups:read", "channels:history", "groups:history", "chat:write", "search:read",
            "users:read"],
    describe_account=a.describe_account, keywords=["chat", "mensaje", "canal", "equipo", "slack"],
    setup_notes="Los mensajes se envían con tu usuario. Slack exige que la redirect URI sea HTTPS.",
    actions=actions(
        Action("list_channels", "Canales públicos y privados que podés ver.", "read",
               obj({"limit": integer(minimum=1, maximum=1000)}), a.list_channels),
        Action("read_history", "Últimos mensajes de un canal (id del canal).", "read",
               obj({"channel": string(), "limit": integer(minimum=1, maximum=200)}, ["channel"]), a.read_history),
        Action("send_message", "Envía un mensaje a un canal o hilo (thread_ts).", "write",
               obj({"channel": string(), "text": string(), "thread_ts": string()}, ["channel", "text"]),
               a.send_message),
        Action("search_messages", "Busca mensajes con la sintaxis de Slack (in:#canal from:@usuario…).", "read",
               obj({"query": string(), "limit": integer(minimum=1, maximum=100)}, ["query"]), a.search_messages),
    ),
)
