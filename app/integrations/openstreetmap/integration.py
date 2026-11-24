from app.sdk import Action, Integration, actions
from app.sdk.schema import integer, number, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="openstreetmap",
    name="OpenStreetMap",
    description="Buscar direcciones y lugares, y obtener la dirección de unas coordenadas",
    category="public",
    color="#7EBC6F",
    auth_type="none",
    keywords=["mapa", "dirección", "geocodificar", "coordenadas", "lugar", "nominatim"],
    setup_notes="Usa Nominatim, que admite como máximo 1 pedido por segundo: LinkHub los espacia solo.",
    actions=actions(
        Action("search", "Busca una dirección o lugar y devuelve coordenadas y dirección.", "read",
               obj({"query": string(), "limit": integer(minimum=1, maximum=20), "language": string()}, ["query"]),
               a.search),
        Action("reverse", "Dirección de unas coordenadas.", "read",
               obj({"latitude": number(), "longitude": number(), "language": string()}, ["latitude", "longitude"]),
               a.reverse),
    ),
)
