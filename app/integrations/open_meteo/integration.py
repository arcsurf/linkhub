from app.sdk import Action, Integration, actions
from app.sdk.schema import integer, number, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="open_meteo",
    name="Open-Meteo",
    description="Clima actual y pronóstico de hasta 16 días para cualquier lugar",
    category="public",
    color="#FF8800",
    auth_type="none",
    keywords=["clima", "tiempo", "pronóstico", "temperatura", "lluvia", "weather"],
    setup_notes="API gratuita para uso no comercial (open-meteo.com).",
    actions=actions(
        Action("get_forecast", "Clima actual y pronóstico diario. Pasá place (ciudad) o latitude/longitude.", "read",
               obj({"place": string("Ciudad, p. ej. 'Córdoba, Argentina'"), "latitude": number(),
                    "longitude": number(), "days": integer(minimum=1, maximum=16)}), a.get_forecast),
        Action("geocode", "Busca un lugar y devuelve coordenadas, país y zona horaria.", "read",
               obj({"name": string(), "count": integer(minimum=1, maximum=20), "language": string()}, ["name"]),
               a.geocode),
    ),
)
