from app.providers.google.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import array, boolean, integer, obj, string

from . import actions as a

_RECIPIENTS = {"anyOf": [string(), array(string())], "description": "Email o lista de emails"}
_COMPOSE = {
    "to": _RECIPIENTS, "cc": _RECIPIENTS, "bcc": _RECIPIENTS,
    "subject": string(), "body": string("Cuerpo del mensaje"),
    "is_html": boolean("true si body es HTML"),
    "thread_id": string("Para responder dentro de un hilo existente"),
    "in_reply_to": string("Message-ID del mensaje al que se responde (header)"),
}

INTEGRATION = Integration(
    id="gmail",
    name="Gmail",
    description="Buscar, leer y enviar emails, y crear borradores",
    category="google",
    color="#EA4335",
    auth_type="oauth2",
    provider="google",
    composio_toolkit="gmail",
    scopes=["https://www.googleapis.com/auth/gmail.modify"],
    describe_account=describe_account,
    keywords=["email", "correo", "mail", "inbox"],
    setup_notes="Habilitá la Gmail API en tu proyecto de Google Cloud. gmail.modify permite leer, enviar y mover a la "
                "papelera, pero no borrar definitivamente.",
    actions=actions(
        Action("list_messages", "Busca mensajes con la sintaxis de Gmail (p. ej. 'from:ana is:unread newer_than:7d'). "
               "Devuelve remitente, asunto, fecha y extracto.", "read",
               obj({"query": string("Consulta de búsqueda de Gmail"), "max_results": integer(minimum=1, maximum=25),
                    "page_token": string(), "label_ids": array(string())}), a.list_messages),
        Action("get_message", "Lee un mensaje completo: headers, cuerpo en texto y lista de adjuntos.", "read",
               obj({"message_id": string(), "max_body_chars": integer()}, ["message_id"]), a.get_message),
        Action("send_email", "Envía un email desde tu cuenta.", "write", obj(_COMPOSE, ["to", "subject", "body"]),
               a.send_email),
        Action("create_draft", "Crea un borrador (no lo envía).", "write", obj(_COMPOSE, ["to", "subject", "body"]),
               a.create_draft),
        Action("trash_message", "Mueve un mensaje a la papelera (se puede recuperar 30 días).", "delete",
               obj({"message_id": string()}, ["message_id"]), a.trash_message),
    ),
)
