from app.providers.microsoft.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import array, obj, string

from . import actions as a

_BOOK = {"path": string("Ruta del .xlsx en OneDrive, p. ej. 'Finanzas/gastos.xlsx'"),
         "item_id": string("Alternativa a path: id del archivo")}
_ROWS = array(array({}), "Filas: [[\"a\", 1], [\"b\", 2]]")

INTEGRATION = Integration(
    id="excel",
    name="Microsoft Excel",
    description="Leer y escribir libros de Excel guardados en OneDrive",
    category="microsoft",
    color="#217346",
    auth_type="oauth2",
    provider="microsoft",
    composio_toolkit="excel",
    scopes=["Files.ReadWrite"],
    describe_account=describe_account,
    keywords=["planilla", "xlsx", "spreadsheet", "tabla"],
    setup_notes="El libro tiene que estar en OneDrive o SharePoint (formato .xlsx).",
    actions=actions(
        Action("list_worksheets", "Hojas y tablas de un libro.", "read", obj(_BOOK), a.list_worksheets),
        Action("get_range", "Lee un rango (p. ej. 'A1:D20'); sin address devuelve el rango usado de la hoja.",
               "read", obj({**_BOOK, "worksheet": string(), "address": string()}, ["worksheet"]), a.get_range),
        Action("update_range", "Sobrescribe un rango con values (mismas dimensiones que address).", "write",
               obj({**_BOOK, "worksheet": string(), "address": string(), "values": _ROWS},
                   ["worksheet", "address", "values"]), a.update_range),
        Action("append_rows", "Agrega filas al final de una tabla de Excel (Insertar → Tabla).", "write",
               obj({**_BOOK, "table": string("Nombre de la tabla, p. ej. 'Tabla1'"), "values": _ROWS},
                   ["table", "values"]), a.append_rows),
    ),
)
