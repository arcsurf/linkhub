from app.sdk import Action, Integration, actions
from app.sdk.schema import obj, string

from . import actions as a

INTEGRATION = Integration(
    id="pypi",
    name="PyPI",
    description="Versión, dependencias y links de paquetes de Python",
    category="public",
    color="#3775A9",
    auth_type="none",
    keywords=["python", "pip", "paquete", "librería", "dependencia"],
    actions=actions(
        Action("get_package", "Datos de un paquete de PyPI (última versión o una específica).", "read",
               obj({"name": string(), "version": string()}, ["name"]), a.get_package),
    ),
)
