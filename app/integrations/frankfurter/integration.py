from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, array, number, obj, string

from . import actions as a

_SYMBOLS = array(string(), "Monedas a devolver, p. ej. [\"EUR\", \"BRL\"]")

INTEGRATION = Integration(
    id="frankfurter",
    name="Frankfurter",
    description="Tipos de cambio oficiales del Banco Central Europeo y conversión de monedas",
    category="public",
    color="#1E3A8A",
    auth_type="none",
    keywords=["divisas", "moneda", "cotización", "euro", "dólar", "conversión", "exchange"],
    setup_notes="Solo las ~30 monedas que publica el BCE (no incluye ARS: para el dólar en Argentina usá DolarAPI).",
    actions=actions(
        Action("latest_rates", "Cotizaciones más recientes desde una moneda base.", "read",
               obj({"base": string("USD por defecto"), "symbols": _SYMBOLS}), a.latest_rates),
        Action("convert", "Convierte un monto entre dos monedas (hoy o en una fecha).", "read",
               obj({"amount": number(), "from": string(), "to": string(), "date": string("AAAA-MM-DD")},
                   ["amount", "from", "to"]), a.convert),
        Action("historical", "Serie de cotizaciones entre dos fechas.", "read",
               obj({"start_date": string(), "end_date": string(), "base": string(), "symbols": _SYMBOLS},
                   ["start_date"]), a.historical),
        Action("currencies", "Monedas disponibles.", "read", EMPTY, a.currencies),
    ),
)
