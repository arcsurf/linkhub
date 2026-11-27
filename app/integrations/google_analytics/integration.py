from app.providers.google.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, array, integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="google_analytics", name="Google Analytics", description="Reportes de tus propiedades de Google Analytics 4",
    category="google", color="#E37400", auth_type="oauth2", provider="google", composio_toolkit="google_analytics",
    scopes=["https://www.googleapis.com/auth/analytics.readonly"], describe_account=describe_account,
    keywords=["analytics", "ga4", "visitas", "tráfico", "métricas", "usuarios"],
    setup_notes="Habilitá la Google Analytics Admin API y la Google Analytics Data API.",
    actions=actions(
        Action("list_properties", "Tus propiedades de GA4 con su property_id.", "read", EMPTY, a.list_properties),
        Action("run_report", "Reporte con métricas (activeUsers, sessions, screenPageViews, conversions…) y "
               "dimensiones (date, country, pagePath, sessionSource…). Fechas AAAA-MM-DD o '7daysAgo', 'today'.",
               "read",
               obj({"property_id": string(), "metrics": array(string()), "dimensions": array(string()),
                    "start_date": string(), "end_date": string(), "limit": integer(minimum=1, maximum=10000)},
                   ["property_id"]), a.run_report),
    ),
)
