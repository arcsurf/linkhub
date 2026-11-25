from app.providers.google.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="google_contacts", name="Google Contactos", description="Buscar, listar y crear contactos",
    category="google", color="#1A73E8", auth_type="oauth2", provider="google",
    scopes=["https://www.googleapis.com/auth/contacts"], describe_account=describe_account,
    keywords=["contactos", "agenda", "teléfono", "email", "people"],
    setup_notes="Habilitá la People API en tu proyecto de Google Cloud.",
    actions=actions(
        Action("search_contacts", "Busca contactos por nombre, email o teléfono.", "read",
               obj({"query": string(), "limit": integer(minimum=1, maximum=30)}, ["query"]), a.search_contacts),
        Action("list_contacts", "Tus contactos (modificados recientemente primero).", "read",
               obj({"limit": integer(minimum=1, maximum=1000), "page_token": string()}), a.list_contacts),
        Action("create_contact", "Crea un contacto.", "write",
               obj({"name": string(), "email": string(), "phone": string(), "organization": string()}, ["name"]),
               a.create_contact),
    ),
)
