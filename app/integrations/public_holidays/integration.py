from app.sdk import Action, Integration, actions
from app.sdk.schema import integer, obj, string

from . import actions as a

_COUNTRY = string("Código ISO de 2 letras (AR por defecto)")

INTEGRATION = Integration(
    id="public_holidays",
    name="Feriados",
    description="Feriados nacionales de más de 100 países",
    category="public",
    color="#DC2626",
    auth_type="none",
    keywords=["feriado", "festivo", "holiday", "calendario", "día no laborable"],
    actions=actions(
        Action("list_holidays", "Feriados de un país en un año.", "read",
               obj({"country": _COUNTRY, "year": integer()}), a.list_holidays),
        Action("next_holidays", "Próximos feriados de un país.", "read", obj({"country": _COUNTRY}), a.next_holidays),
        Action("is_holiday", "Indica si una fecha (hoy por defecto) es feriado.", "read",
               obj({"country": _COUNTRY, "date": string("AAAA-MM-DD")}), a.is_holiday),
    ),
)
