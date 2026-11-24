from app.sdk import Action, Integration, actions
from app.sdk.schema import integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="hacker_news",
    name="Hacker News",
    description="Historias destacadas, búsqueda y comentarios de Hacker News",
    category="public",
    color="#FF6600",
    auth_type="none",
    keywords=["hn", "ycombinator", "noticias", "tecnología", "startups"],
    actions=actions(
        Action("top_stories", "Historias de la portada (top, new, best, ask o show).", "read",
               obj({"kind": string(enum=["top", "new", "best", "ask", "show"]),
                    "limit": integer(minimum=1, maximum=30)}), a.top_stories),
        Action("search", "Busca historias o comentarios por texto.", "read",
               obj({"query": string(), "tags": string("story, comment, ask_hn, show_hn…"),
                    "sort": string(enum=["relevance", "date"]), "limit": integer(minimum=1, maximum=50)}, ["query"]),
               a.search),
        Action("get_item", "Una historia con sus comentarios en texto plano.", "read",
               obj({"id": integer(), "max_comments": integer(minimum=0, maximum=100)}, ["id"]), a.get_item),
    ),
)
