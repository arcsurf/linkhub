from app.sdk import Action, Integration, actions
from app.sdk.schema import array, boolean, integer, obj, string

from . import actions as a

_SITE = string("Sitio de la red (stackoverflow por defecto, también es.stackoverflow, superuser, serverfault…)")

INTEGRATION = Integration(
    id="stack_exchange",
    name="Stack Overflow",
    description="Buscar preguntas y leer las mejores respuestas de Stack Overflow y la red Stack Exchange",
    category="public",
    color="#F58025",
    auth_type="none",
    keywords=["stackoverflow", "programación", "error", "pregunta", "respuesta", "código"],
    setup_notes="Sin API key Stack Exchange permite unos 300 pedidos por día por IP.",
    actions=actions(
        Action("search_questions", "Busca preguntas por texto y etiquetas.", "read",
               obj({"query": string(), "site": _SITE, "tagged": array(string()), "accepted_only": boolean(),
                    "sort": string(enum=["relevance", "votes", "creation", "activity"]),
                    "limit": integer(minimum=1, maximum=30)}, ["query"]), a.search_questions),
        Action("get_answers", "Las respuestas más votadas de una pregunta, en texto.", "read",
               obj({"question_id": integer(), "site": _SITE, "limit": integer(minimum=1, maximum=10),
                    "max_chars": integer()}, ["question_id"]), a.get_answers),
    ),
)
