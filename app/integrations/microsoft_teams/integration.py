from app.providers.microsoft.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, boolean, integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="microsoft_teams", name="Microsoft Teams", description="Equipos, canales y chats: leer y enviar mensajes",
    category="microsoft", color="#5059C9", auth_type="oauth2", provider="microsoft", composio_toolkit="microsoft_teams",
    scopes=["Team.ReadBasic.All", "Channel.ReadBasic.All", "ChannelMessage.Send", "ChannelMessage.Read.All",
            "Chat.ReadWrite"],
    describe_account=describe_account, keywords=["teams", "chat", "canal", "mensaje", "equipo"],
    setup_notes="Solo cuentas de trabajo o escuela (no cuentas personales de Microsoft). Leer mensajes de canales "
                "(ChannelMessage.Read.All) puede requerir el consentimiento de un administrador del tenant.",
    actions=actions(
        Action("list_teams", "Equipos a los que pertenecés.", "read", EMPTY, a.list_teams),
        Action("list_channels", "Canales de un equipo.", "read", obj({"team_id": string()}, ["team_id"]), a.list_channels),
        Action("list_channel_messages", "Últimos mensajes de un canal.", "read",
               obj({"team_id": string(), "channel_id": string(), "limit": integer(minimum=1, maximum=50)},
                   ["team_id", "channel_id"]), a.list_channel_messages),
        Action("send_channel_message", "Publica un mensaje en un canal.", "write",
               obj({"team_id": string(), "channel_id": string(), "text": string(), "is_html": boolean()},
                   ["team_id", "channel_id", "text"]), a.send_channel_message),
        Action("list_chats", "Tus chats recientes (1:1 y grupales).", "read",
               obj({"limit": integer(minimum=1, maximum=50)}), a.list_chats),
        Action("send_chat_message", "Envía un mensaje en un chat.", "write",
               obj({"chat_id": string(), "text": string(), "is_html": boolean()}, ["chat_id", "text"]),
               a.send_chat_message),
    ),
)
