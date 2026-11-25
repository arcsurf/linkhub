from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="discord", name="Discord", description="Enviar y leer mensajes en canales de tus servidores con el bot de tu app",
    category="productivity", color="#5865F2", auth_type="oauth2", provider="discord",
    scopes=["bot"], describe_account=a.describe_account,
    keywords=["discord", "chat", "servidor", "canal", "comunidad", "bot"],
    setup_notes="Al conectar elegís a qué servidor se suma el bot. Los mensajes los publica el bot (Discord no "
                "permite que una app escriba como tu usuario).",
    actions=actions(
        Action("get_me", "Tu usuario y el servidor donde está el bot.", "read", EMPTY, a.get_me),
        Action("list_guilds", "Servidores en los que estás.", "read", EMPTY, a.list_guilds),
        Action("list_channels", "Canales de texto de un servidor (por defecto, el del bot).", "read",
               obj({"guild_id": string()}), a.list_channels),
        Action("send_message", "Envía un mensaje a un canal (como el bot).", "write",
               obj({"channel_id": string(), "content": string(), "reply_to_message_id": string()},
                   ["channel_id", "content"]), a.send_message),
        Action("read_messages", "Últimos mensajes de un canal.", "read",
               obj({"channel_id": string(), "limit": integer(minimum=1, maximum=100)}, ["channel_id"]),
               a.read_messages),
    ),
)
