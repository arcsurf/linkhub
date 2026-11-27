from app.providers.google.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import obj, string

from . import actions as a

_ID = string("Id de la presentación (entre /d/ y /edit en la URL)")

INTEGRATION = Integration(
    id="google_slides", name="Google Slides", description="Leer, crear y agregar diapositivas a presentaciones",
    category="google", color="#FBBC04", auth_type="oauth2", provider="google", composio_toolkit="googleslides",
    scopes=["https://www.googleapis.com/auth/presentations"], describe_account=describe_account,
    keywords=["presentación", "diapositivas", "slides", "powerpoint"],
    setup_notes="Habilitá la Google Slides API en tu proyecto de Google Cloud.",
    actions=actions(
        Action("get_presentation", "Título y texto de cada diapositiva.", "read",
               obj({"presentation_id": _ID}, ["presentation_id"]), a.get_presentation),
        Action("create_presentation", "Crea una presentación vacía.", "write",
               obj({"title": string()}, ["title"]), a.create_presentation),
        Action("add_slide", "Agrega una diapositiva con título y texto al final.", "write",
               obj({"presentation_id": _ID, "title": string(), "body": string()}, ["presentation_id"]), a.add_slide),
    ),
)
