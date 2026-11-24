from app.sdk import Action, Integration, actions
from app.sdk.schema import array, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="coingecko",
    name="CoinGecko",
    description="Precios de criptomonedas (solo consulta, no opera)",
    category="public",
    color="#8DC63F",
    auth_type="none",
    keywords=["cripto", "bitcoin", "ethereum", "precio", "crypto"],
    setup_notes="La API pública tiene un límite bajo de pedidos por minuto; los precios se cachean 60 s.",
    actions=actions(
        Action("get_prices", "Precio, variación 24 h y capitalización. ids de CoinGecko (bitcoin, ethereum…).",
               "read", obj({"ids": array(string()), "vs_currencies": array(string("usd, eur, ars…"))}, ["ids"]),
               a.get_prices),
        Action("search_coins", "Busca el id de CoinGecko de una moneda por nombre o símbolo.", "read",
               obj({"query": string()}, ["query"]), a.search_coins),
    ),
)
