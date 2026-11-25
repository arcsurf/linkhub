from app.sdk import Action, Integration, actions
from app.sdk.schema import boolean, integer, obj, string

from . import actions as a

_RATING = string("Clasificación máxima: g (todo público, por defecto), pg, pg-13, r", enum=["g", "pg", "pg-13", "r"])

INTEGRATION = Integration(
    id="giphy", name="Giphy", description="Buscar GIFs y stickers, tendencias y GIFs al azar",
    category="social", color="#FF6666", auth_type="app", provider="giphy",
    keywords=["gif", "sticker", "meme", "animación"],
    setup_notes="Se configura con la API key en Configuración → Giphy.",
    actions=actions(
        Action("search", "Busca GIFs (o stickers) por texto.", "read",
               obj({"query": string(), "stickers": boolean(), "limit": integer(minimum=1, maximum=50),
                    "rating": _RATING, "lang": string()}, ["query"]), a.search),
        Action("trending", "GIFs en tendencia.", "read",
               obj({"limit": integer(minimum=1, maximum=50), "rating": _RATING}), a.trending),
        Action("random", "Un GIF al azar (opcionalmente de un tema).", "read",
               obj({"tag": string(), "rating": _RATING}), a.random),
    ),
)
