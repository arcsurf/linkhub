from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="dolar_api",
    name="Dólar Argentina",
    description="Cotización del dólar en Argentina: oficial, blue, MEP, CCL, tarjeta, mayorista y cripto",
    category="public",
    color="#16A34A",
    auth_type="none",
    keywords=["dólar", "blue", "mep", "ccl", "argentina", "cotización", "pesos", "ars"],
    setup_notes="Datos de dolarapi.com (proyecto comunitario). Se cachean 5 minutos.",
    actions=actions(
        Action("get_dollar_rates", "Compra y venta de todos los tipos de dólar, o de uno (type).", "read",
               obj({"type": string("oficial, blue, bolsa (MEP), contadoconliqui, tarjeta, mayorista, cripto")}),
               a.get_dollar_rates),
        Action("get_other_currencies", "Cotización en pesos de euro, real, peso chileno y uruguayo.", "read",
               EMPTY, a.get_other_currencies),
    ),
)
