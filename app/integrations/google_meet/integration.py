from app.providers.google.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="google_meet", name="Google Meet", description="Crear salas de reunión y ver tus reuniones pasadas",
    category="google", color="#00897B", auth_type="oauth2", provider="google", composio_toolkit="googlemeet",
    scopes=["https://www.googleapis.com/auth/meetings.space.created",
            "https://www.googleapis.com/auth/meetings.space.readonly"],
    describe_account=describe_account, keywords=["reunión", "videollamada", "meet", "link"],
    setup_notes="Habilitá la Google Meet REST API. Para agendar una reunión con invitados usá Google Calendar "
                "(create_event con add_meet_link).",
    actions=actions(
        Action("create_meeting", "Crea una sala de Meet y devuelve el link.", "write",
               obj({"access_type": string(enum=["OPEN", "TRUSTED", "RESTRICTED"])}), a.create_meeting),
        Action("get_meeting", "Datos de una sala (spaces/<id> o el código de reunión).", "read",
               obj({"space": string()}, ["space"]), a.get_meeting),
        Action("list_past_meetings", "Reuniones pasadas en salas que creaste.", "read",
               obj({"limit": integer(minimum=1, maximum=100)}), a.list_past_meetings),
    ),
)
