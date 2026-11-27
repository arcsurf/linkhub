from app.sdk import Action, Integration, actions
from app.sdk.schema import integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="notion", name="Notion", description="Buscar, leer y escribir páginas y bases de datos de Notion",
    category="productivity", color="#000000", auth_type="oauth2", provider="notion", composio_toolkit="notion",
    describe_account=a.describe_account, keywords=["notas", "wiki", "documentos", "base de datos", "tareas"],
    setup_notes="Notion solo le da acceso a las páginas que elijas al conectar. Para sumar más, volvé a conectar.",
    actions=actions(
        Action("search", "Busca páginas y bases de datos compartidas con LinkHub.", "read",
               obj({"query": string(), "type": string(enum=["page", "database"]),
                    "limit": integer(minimum=1, maximum=100)}), a.search),
        Action("get_page", "Título y texto de una página.", "read", obj({"page_id": string()}, ["page_id"]), a.get_page),
        Action("create_page", "Crea una subpágina (cada línea de text es un párrafo).", "write",
               obj({"parent_page_id": string(), "title": string(), "text": string()}, ["parent_page_id", "title"]),
               a.create_page),
        Action("append_text", "Agrega párrafos al final de una página.", "write",
               obj({"page_id": string(), "text": string()}, ["page_id", "text"]), a.append_text),
        Action("query_database", "Filas de una base de datos (filter opcional con la sintaxis de Notion).", "read",
               obj({"database_id": string(), "filter": obj(), "limit": integer(minimum=1, maximum=100)},
                   ["database_id"]), a.query_database),
    ),
)
