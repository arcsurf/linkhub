from app.sdk import Action, Integration, actions
from app.sdk.schema import integer, obj, string

from . import actions as a

_COUNTRY = string("Código ISO de 2 o 3 letras (AR, ARG…)")

INTEGRATION = Integration(
    id="world_bank",
    name="Banco Mundial",
    description="Datos de países e indicadores: población, PBI, inflación, desempleo y más",
    category="public",
    color="#002244",
    auth_type="none",
    keywords=["país", "países", "población", "pbi", "gdp", "inflación", "economía", "estadísticas", "capital"],
    actions=actions(
        Action("get_country", "Capital, región, nivel de ingreso y coordenadas de un país.", "read",
               obj({"country": _COUNTRY}, ["country"]), a.get_country),
        Action("search_countries", "Busca el código de un país por nombre (en inglés).", "read",
               obj({"query": string()}, ["query"]), a.search_countries),
        Action("get_indicator", "Últimos valores de un indicador. Atajos: " + ", ".join(sorted(a.INDICATORS)) +
               "; o cualquier código del Banco Mundial (p. ej. SP.POP.TOTL).", "read",
               obj({"country": _COUNTRY, "indicator": string(), "years": integer(minimum=1, maximum=60)},
                   ["country", "indicator"]), a.get_indicator),
    ),
)
