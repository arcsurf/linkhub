from app.providers.google.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import array, integer, obj, string

from . import actions as a

_ID = string("Id del formulario (entre /d/ y /edit en la URL de edición)")

INTEGRATION = Integration(
    id="google_forms", name="Google Forms", description="Ver formularios y sus respuestas, y crear formularios",
    category="google", color="#7248B9", auth_type="oauth2", provider="google",
    scopes=["https://www.googleapis.com/auth/forms.body", "https://www.googleapis.com/auth/forms.responses.readonly"],
    describe_account=describe_account, keywords=["formulario", "encuesta", "respuestas", "forms"],
    setup_notes="Habilitá la Google Forms API.",
    actions=actions(
        Action("get_form", "Título, link para responder y preguntas de un formulario.", "read",
               obj({"form_id": _ID}, ["form_id"]), a.get_form),
        Action("list_responses", "Respuestas del formulario con el texto de cada pregunta.", "read",
               obj({"form_id": _ID, "limit": integer(minimum=1, maximum=5000)}, ["form_id"]), a.list_responses),
        Action("create_form", "Crea un formulario con preguntas de texto corto.", "write",
               obj({"title": string(), "description": string(), "questions": array(string())}, ["title"]),
               a.create_form),
    ),
)
