from app.sdk import Action, Integration, actions
from app.sdk.schema import boolean, integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="dropbox", name="Dropbox", description="Buscar, leer, subir y compartir archivos de Dropbox",
    category="productivity", color="#0061FF", auth_type="oauth2", provider="dropbox", composio_toolkit="dropbox",
    scopes=["files.metadata.read", "files.content.read", "files.content.write", "sharing.write", "sharing.read"],
    describe_account=a.describe_account, keywords=["archivos", "nube", "dropbox", "compartir"],
    setup_notes="En la app de Dropbox marcá los permisos account_info.read, files.metadata.read, files.content.read, "
                "files.content.write, sharing.read y sharing.write.",
    actions=actions(
        Action("list_folder", "Contenido de una carpeta (raíz por defecto).", "read",
               obj({"path": string(), "limit": integer(minimum=1, maximum=2000)}), a.list_folder),
        Action("search", "Busca archivos y carpetas por nombre o contenido.", "read",
               obj({"query": string(), "limit": integer(minimum=1, maximum=100)}, ["query"]), a.search),
        Action("get_file", "Contenido de texto de un archivo (máx. 1 MB).", "read",
               obj({"path": string()}, ["path"]), a.get_file),
        Action("upload_file", "Sube un archivo (texto en content o binario en content_base64).", "write",
               obj({"path": string("Ruta destino, p. ej. /Notas/hoy.txt"), "content": string(),
                    "content_base64": string(), "overwrite": boolean()}, ["path"]), a.upload_file),
        Action("create_shared_link", "Crea (o devuelve) un link para compartir un archivo o carpeta.", "write",
               obj({"path": string()}, ["path"]), a.create_shared_link),
    ),
)
