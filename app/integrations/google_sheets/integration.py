from app.providers.google.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import array, boolean, obj, string

from . import actions as a

_ID = string("Id de la planilla (lo que va entre /d/ y /edit en la URL)")
_RANGE = string("Rango A1, p. ej. 'Hoja1!A1:D20' o 'Hoja1'")
_ROWS = array(array({}), "Filas: [[\"a\", 1], [\"b\", 2]]")

INTEGRATION = Integration(
    id="google_sheets",
    name="Google Sheets",
    description="Leer y escribir planillas de cálculo",
    category="google",
    color="#34A853",
    auth_type="oauth2",
    provider="google",
    composio_toolkit="googlesheets",
    scopes=["https://www.googleapis.com/auth/spreadsheets"],
    describe_account=describe_account,
    keywords=["planilla", "spreadsheet", "excel", "tabla"],
    setup_notes="Habilitá la Google Sheets API en tu proyecto de Google Cloud.",
    actions=actions(
        Action("get_spreadsheet", "Título, URL y hojas de una planilla.", "read",
               obj({"spreadsheet_id": _ID}, ["spreadsheet_id"]), a.get_spreadsheet),
        Action("get_values", "Lee los valores de un rango.", "read",
               obj({"spreadsheet_id": _ID, "range": _RANGE,
                    "render": string(enum=["FORMATTED_VALUE", "UNFORMATTED_VALUE", "FORMULA"])},
                   ["spreadsheet_id", "range"]), a.get_values),
        Action("append_rows", "Agrega filas al final de la tabla que hay en el rango.", "write",
               obj({"spreadsheet_id": _ID, "range": _RANGE, "values": _ROWS,
                    "raw": boolean("true: no interpretar fórmulas ni formatos")},
                   ["spreadsheet_id", "range", "values"]), a.append_rows),
        Action("update_values", "Sobrescribe las celdas de un rango.", "write",
               obj({"spreadsheet_id": _ID, "range": _RANGE, "values": _ROWS, "raw": boolean()},
                   ["spreadsheet_id", "range", "values"]), a.update_values),
        Action("create_spreadsheet", "Crea una planilla nueva.", "write",
               obj({"title": string(), "sheet_titles": array(string())}, ["title"]), a.create_spreadsheet),
    ),
)
