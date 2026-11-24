from app.sdk import Action, Integration, actions
from app.sdk.schema import integer, obj, string

from . import actions as a

_REPO = string("dueño/nombre, p. ej. fastapi/fastapi")

INTEGRATION = Integration(
    id="github_public",
    name="GitHub (público)",
    description="Buscar repositorios públicos y leer su información y README",
    category="public",
    color="#181717",
    auth_type="none",
    keywords=["repositorio", "código", "open source", "readme"],
    setup_notes="Sin autenticación GitHub permite 60 pedidos por hora por IP. Para tus repos privados usá la "
                "integración GitHub.",
    actions=actions(
        Action("search_repositories", "Busca repos públicos (sintaxis de GitHub: 'mcp language:python stars:>100').",
               "read", obj({"query": string(), "sort": string(enum=["stars", "forks", "updated"]),
                            "limit": integer(minimum=1, maximum=50)}, ["query"]), a.search_repositories),
        Action("get_repository", "Datos de un repo público y su última release.", "read",
               obj({"repo": _REPO}, ["repo"]), a.get_repository),
        Action("get_readme", "README de un repo público en texto.", "read",
               obj({"repo": _REPO, "max_chars": integer()}, ["repo"]), a.get_readme),
    ),
)
