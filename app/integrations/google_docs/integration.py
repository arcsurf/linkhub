from app.providers.google.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import boolean, obj, string

from . import actions as a

_ID = string("Id del documento (lo que va entre /d/ y /edit en la URL)")

INTEGRATION = Integration(
    id="google_docs",
    name="Google Docs",
    description="Leer, crear y escribir documentos",
    category="google",
    color="#4285F4",
    auth_type="oauth2",
    provider="google",
    composio_toolkit="googledocs",
    scopes=["https://www.googleapis.com/auth/documents"],
    describe_account=describe_account,
    keywords=["documento", "texto", "docs", "escribir"],
    setup_notes="Habilitá la Google Docs API en tu proyecto de Google Cloud.",
    actions=actions(
        Action("get_document", "Título y texto completo de un documento (incluye tablas).", "read",
               obj({"document_id": _ID}, ["document_id"]), a.get_document),
        Action("create_document", "Crea un documento, opcionalmente con texto inicial.", "write",
               obj({"title": string(), "text": string()}, ["title"]), a.create_document),
        Action("append_text", "Agrega texto al final del documento (en un párrafo nuevo por defecto).", "write",
               obj({"document_id": _ID, "text": string(), "new_paragraph": boolean()}, ["document_id", "text"]),
               a.append_text),
    ),
)
