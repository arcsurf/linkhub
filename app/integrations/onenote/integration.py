from app.providers.microsoft.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="onenote", name="OneNote", description="Blocs de notas, secciones y páginas: leer y crear notas",
    category="microsoft", color="#7719AA", auth_type="oauth2", provider="microsoft", composio_toolkit="onenote",
    scopes=["Notes.ReadWrite"], describe_account=describe_account,
    keywords=["notas", "onenote", "cuaderno", "apuntes"],
    actions=actions(
        Action("list_notebooks", "Tus blocs de notas.", "read", EMPTY, a.list_notebooks),
        Action("list_sections", "Secciones (de un bloc o todas).", "read",
               obj({"notebook_id": string()}), a.list_sections),
        Action("list_pages", "Páginas recientes (de una sección o todas).", "read",
               obj({"section_id": string(), "limit": integer(minimum=1, maximum=100)}), a.list_pages),
        Action("get_page", "Texto de una página.", "read", obj({"page_id": string()}, ["page_id"]), a.get_page),
        Action("create_page", "Crea una página en una sección (cada línea de text es un párrafo).", "write",
               obj({"section_id": string(), "title": string(), "text": string()}, ["section_id", "title"]),
               a.create_page),
    ),
)
