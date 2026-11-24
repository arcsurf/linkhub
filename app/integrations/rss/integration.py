from app.sdk import Action, Integration, actions
from app.sdk.schema import integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="rss",
    name="RSS / Atom",
    description="Leer las últimas entradas de cualquier feed RSS o Atom público",
    category="public",
    color="#FFA500",
    auth_type="none",
    keywords=["feed", "noticias", "blog", "podcast", "suscripción"],
    setup_notes="Por seguridad no se pueden leer direcciones de la red interna (localhost, 10.x, 192.168.x…).",
    actions=actions(
        Action("read_feed", "Últimas entradas de un feed (título, link, fecha y resumen).", "read",
               obj({"url": string("URL del feed RSS o Atom"), "limit": integer(minimum=1, maximum=50),
                    "summary_chars": integer(minimum=0, maximum=5000)}, ["url"]), a.read_feed),
    ),
)
