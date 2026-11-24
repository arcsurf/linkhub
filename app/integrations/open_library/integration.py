from app.sdk import Action, Integration, actions
from app.sdk.schema import integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="open_library",
    name="Open Library",
    description="Buscar libros por título, autor o ISBN",
    category="public",
    color="#E1DCC5",
    auth_type="none",
    keywords=["libros", "isbn", "autor", "biblioteca", "lectura"],
    actions=actions(
        Action("search_books", "Busca libros por título, autor o tema.", "read",
               obj({"query": string(), "language": string("Código de 3 letras, p. ej. spa"),
                    "limit": integer(minimum=1, maximum=50)}, ["query"]), a.search_books),
        Action("get_book_by_isbn", "Datos de una edición por ISBN.", "read",
               obj({"isbn": string()}, ["isbn"]), a.get_book_by_isbn),
    ),
)
