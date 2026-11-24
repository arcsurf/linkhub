from app.sdk import Action, Integration, actions
from app.sdk.schema import integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="npm",
    name="npm",
    description="Buscar paquetes de JavaScript y ver versión, dependencias y descargas",
    category="public",
    color="#CB3837",
    auth_type="none",
    keywords=["javascript", "node", "paquete", "librería", "dependencia"],
    actions=actions(
        Action("search_packages", "Busca paquetes por texto.", "read",
               obj({"query": string(), "limit": integer(minimum=1, maximum=50)}, ["query"]), a.search_packages),
        Action("get_package", "Datos de un paquete (última versión o una específica) y descargas semanales.", "read",
               obj({"name": string(), "version": string()}, ["name"]), a.get_package),
    ),
)
