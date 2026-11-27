from app.providers.google.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, array, integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="google_search_console", name="Google Search Console",
    description="Clics, impresiones y posición de tus sitios en Google",
    category="google", color="#458CF5", auth_type="oauth2", provider="google", composio_toolkit="google_search_console",
    scopes=["https://www.googleapis.com/auth/webmasters.readonly"], describe_account=describe_account,
    keywords=["seo", "búsquedas", "google", "sitio web", "posicionamiento"],
    setup_notes="Habilitá la Google Search Console API.",
    actions=actions(
        Action("list_sites", "Sitios verificados en tu Search Console.", "read", EMPTY, a.list_sites),
        Action("query_performance", "Rendimiento en búsquedas (últimos 28 días por defecto), agrupado por query, "
               "page, country, device o date.", "read",
               obj({"site_url": string("Tal como figura en list_sites (https://… o sc-domain:…)"),
                    "start_date": string("AAAA-MM-DD"), "end_date": string("AAAA-MM-DD"),
                    "dimensions": array(string()), "limit": integer(minimum=1, maximum=1000)}, ["site_url"]),
               a.query_performance),
    ),
)
