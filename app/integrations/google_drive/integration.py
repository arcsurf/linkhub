from app.providers.google.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import boolean, integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="google_drive",
    name="Google Drive",
    description="Buscar, leer y subir archivos y carpetas",
    category="google",
    color="#4285F4",
    auth_type="oauth2",
    provider="google",
    composio_toolkit="googledrive",
    scopes=["https://www.googleapis.com/auth/drive"],
    describe_account=describe_account,
    keywords=["archivos", "drive", "carpeta", "documentos"],
    setup_notes="Habilitá la Google Drive API en tu proyecto de Google Cloud.",
    actions=actions(
        Action("list_files", "Lista o busca archivos (más recientes primero). 'query' acepta la sintaxis de Drive "
               "(p. ej. \"mimeType='application/pdf'\").", "read",
               obj({"query": string(), "name_contains": string(), "folder_id": string(),
                    "page_size": integer(minimum=1, maximum=100), "page_token": string(), "order_by": string()}),
               a.list_files),
        Action("get_file", "Metadatos de un archivo; con include_content=true devuelve el texto (Docs se exportan "
               "a texto y Sheets a CSV, máx. 1 MB).", "read",
               obj({"file_id": string(), "include_content": boolean()}, ["file_id"]), a.get_file),
        Action("upload_file", "Sube un archivo (texto en content o binario en content_base64, máx. 5 MB). "
               "convert_to='application/vnd.google-apps.document' lo convierte en Google Doc.", "write",
               obj({"name": string(), "content": string(), "content_base64": string(), "mime_type": string(),
                    "folder_id": string(), "convert_to": string()}, ["name"]), a.upload_file),
        Action("create_folder", "Crea una carpeta.", "write",
               obj({"name": string(), "parent_id": string()}, ["name"]), a.create_folder),
        Action("trash_file", "Mueve un archivo a la papelera de Drive.", "delete",
               obj({"file_id": string()}, ["file_id"]), a.trash_file),
    ),
)
