from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, boolean, integer, obj, string

from . import actions as a

_CHAT = {"anyOf": [string(), integer()], "description": "chat_id (ver get_updates) o @canal"}

INTEGRATION = Integration(
    id="telegram", name="Telegram", description="Enviar mensajes y fotos con tu bot y ver lo que le escriben",
    category="productivity", color="#26A5E4", auth_type="app", provider="telegram",
    keywords=["telegram", "bot", "mensaje", "chat", "notificación"],
    setup_notes="Se configura con el token del bot en Configuración → Telegram. Para escribirte, el bot necesita que "
                "le hayas mandado /start antes.",
    actions=actions(
        Action("get_bot", "Datos del bot configurado.", "read", EMPTY, a.get_bot),
        Action("get_updates", "Mensajes recientes recibidos por el bot (para conocer los chat_id).", "read",
               obj({"limit": integer(minimum=1, maximum=100)}), a.get_updates),
        Action("send_message", "Envía un mensaje de texto.", "write",
               obj({"chat_id": _CHAT, "text": string(), "parse_mode": string(enum=["Markdown", "MarkdownV2", "HTML"]),
                    "silent": boolean()}, ["chat_id", "text"]), a.send_message),
        Action("send_photo", "Envía una foto por URL pública HTTPS.", "write",
               obj({"chat_id": _CHAT, "photo_url": string(), "caption": string()}, ["chat_id", "photo_url"]),
               a.send_photo),
    ),
)
