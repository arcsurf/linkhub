from app.sdk import Action, Integration, actions
from app.sdk.schema import integer, obj, string

from . import actions as a

_LANG = string("Código de idioma de Wikipedia (es por defecto)")

INTEGRATION = Integration(
    id="wikipedia",
    name="Wikipedia",
    description="Buscar artículos y leer resúmenes o el texto completo",
    category="public",
    color="#000000",
    auth_type="none",
    keywords=["enciclopedia", "wiki", "artículo", "definición"],
    actions=actions(
        Action("search", "Busca artículos por texto.", "read",
               obj({"query": string(), "lang": _LANG, "limit": integer(minimum=1, maximum=20)}, ["query"]), a.search),
        Action("get_summary", "Resumen corto de un artículo (primer párrafo, descripción e imagen).", "read",
               obj({"title": string(), "lang": _LANG}, ["title"]), a.get_summary),
        Action("get_article", "Texto completo de un artículo en texto plano.", "read",
               obj({"title": string(), "lang": _LANG, "max_chars": integer()}, ["title"]), a.get_article),
    ),
)
