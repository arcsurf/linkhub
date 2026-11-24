from app.sdk import Action, Integration, actions
from app.sdk.schema import integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="arxiv",
    name="arXiv",
    description="Buscar papers científicos y leer sus resúmenes",
    category="public",
    color="#B31B1B",
    auth_type="none",
    keywords=["papers", "ciencia", "investigación", "académico", "preprint"],
    actions=actions(
        Action("search_papers", "Busca papers por texto o con la sintaxis de arXiv (ti:, au:, cat:cs.AI…).", "read",
               obj({"query": string(), "sort": string(enum=["relevance", "date"]),
                    "limit": integer(minimum=1, maximum=50)}, ["query"]), a.search_papers),
        Action("get_paper", "Título, autores, resumen y PDF de un paper por su id (p. ej. 2401.12345).", "read",
               obj({"arxiv_id": string()}, ["arxiv_id"]), a.get_paper),
    ),
)
