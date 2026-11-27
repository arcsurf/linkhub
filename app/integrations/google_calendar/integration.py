from app.providers.google.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, array, boolean, integer, obj, string

from . import actions as a

_CAL = string("Id del calendario ('primary' por defecto)")

INTEGRATION = Integration(
    id="google_calendar",
    name="Google Calendar",
    description="Ver, crear y borrar eventos de tus calendarios",
    category="google",
    color="#4285F4",
    auth_type="oauth2",
    provider="google",
    composio_toolkit="googlecalendar",
    scopes=["https://www.googleapis.com/auth/calendar.events", "https://www.googleapis.com/auth/calendar.readonly"],
    describe_account=describe_account,
    keywords=["agenda", "eventos", "reunión", "calendario", "meet"],
    setup_notes="Habilitá la Google Calendar API en tu proyecto de Google Cloud.",
    actions=actions(
        Action("list_calendars", "Lista tus calendarios con su id.", "read", EMPTY, a.list_calendars),
        Action("list_events", "Próximos eventos (desde ahora, o entre time_min y time_max en ISO 8601).", "read",
               obj({"calendar_id": _CAL, "time_min": string(fmt="date-time"), "time_max": string(fmt="date-time"),
                    "query": string(), "max_results": integer(minimum=1, maximum=250), "page_token": string()}),
               a.list_events),
        Action("create_event", "Crea un evento. start/end en ISO 8601 con zona (2026-11-25T10:00:00-03:00) o "
               "AAAA-MM-DD para día completo.", "write",
               obj({"summary": string(), "start": string(), "end": string(), "time_zone": string("p. ej. America/Argentina/Buenos_Aires"),
                    "description": string(), "location": string(), "attendees": array(string()),
                    "notify_attendees": boolean(), "add_meet_link": boolean(), "calendar_id": _CAL},
                   ["summary", "start", "end"]), a.create_event),
        Action("delete_event", "Borra un evento.", "delete",
               obj({"event_id": string(), "calendar_id": _CAL, "notify_attendees": boolean()}, ["event_id"]),
               a.delete_event),
    ),
)
