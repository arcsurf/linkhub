from app.providers.microsoft.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import boolean, integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="onedrive",
    name="Microsoft OneDrive",
    description="Buscar, leer y subir archivos en tu OneDrive",
    category="microsoft",
    color="#0364B8",
    auth_type="oauth2",
    provider="microsoft",
    composio_toolkit="one_drive",
    scopes=["Files.ReadWrite"],
    describe_account=describe_account,
    keywords=["archivos", "drive", "nube", "onedrive"],
    actions=actions(
        Action("list_files", "Contenido de una carpeta (raíz por defecto) o búsqueda por texto.", "read",
               obj({"path": string("Ruta de la carpeta, p. ej. 'Documentos/Facturas'"), "search": string(),
                    "top": integer(minimum=1, maximum=200)}), a.list_files),
        Action("get_file", "Metadatos de un archivo por ruta; con include_content=true devuelve el texto (máx. 1 MB).",
               "read", obj({"path": string(), "include_content": boolean()}, ["path"]), a.get_file),
        Action("upload_file", "Sube un archivo de hasta 4 MB a una ruta (texto en content o binario en "
               "content_base64). Si existe, lo renombra salvo overwrite=true.", "write",
               obj({"path": string("Ruta destino con nombre, p. ej. 'Notas/hoy.txt'"), "content": string(),
                    "content_base64": string(), "mime_type": string(), "overwrite": boolean()}, ["path"]),
               a.upload_file),
        Action("create_folder", "Crea una carpeta.", "write",
               obj({"name": string(), "parent_path": string()}, ["name"]), a.create_folder),
    ),
)
