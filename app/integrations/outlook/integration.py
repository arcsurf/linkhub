from app.providers.microsoft.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import array, boolean, integer, obj, string

from . import actions as a

_RECIPIENTS = {"anyOf": [string(), array(string())], "description": "Email o lista de emails"}

INTEGRATION = Integration(
    id="outlook",
    name="Outlook",
    description="Correo y calendario de Outlook / Microsoft 365",
    category="microsoft",
    color="#0078D4",
    auth_type="oauth2",
    provider="microsoft",
    composio_toolkit="outlook",
    scopes=["Mail.ReadWrite", "Mail.Send", "Calendars.ReadWrite"],
    describe_account=describe_account,
    keywords=["email", "correo", "hotmail", "calendario", "office", "365"],
    actions=actions(
        Action("list_messages", "Últimos mensajes de una carpeta (inbox por defecto) o búsqueda de texto.", "read",
               obj({"folder": string("inbox, sentitems, drafts, archive o id de carpeta"), "search": string(),
                    "unread_only": boolean(), "top": integer(minimum=1, maximum=50)}), a.list_messages),
        Action("get_message", "Lee un mensaje completo en texto.", "read",
               obj({"message_id": string()}, ["message_id"]), a.get_message),
        Action("send_mail", "Envía un email.", "write",
               obj({"to": _RECIPIENTS, "cc": _RECIPIENTS, "bcc": _RECIPIENTS, "subject": string(),
                    "body": string(), "is_html": boolean(), "save_to_sent": boolean()}, ["to", "subject", "body"]),
               a.send_mail),
        Action("list_events", "Eventos del calendario entre start y end (por defecto, los próximos 7 días).", "read",
               obj({"start": string(fmt="date-time"), "end": string(fmt="date-time"),
                    "time_zone": string("Zona IANA o de Windows para mostrar las horas"),
                    "top": integer(minimum=1, maximum=100)}), a.list_events),
        Action("create_event", "Crea un evento. start/end sin zona (2026-11-25T10:00:00) + time_zone.", "write",
               obj({"subject": string(), "start": string(), "end": string(), "time_zone": string(),
                    "body": string(), "location": string(), "attendees": array(string()),
                    "online_meeting": boolean("Crear reunión de Teams (solo cuentas de trabajo)")},
                   ["subject", "start", "end"]), a.create_event),
    ),
)
