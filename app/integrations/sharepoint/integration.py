from app.providers.microsoft.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="sharepoint", name="SharePoint", description="Buscar sitios y leer documentos de SharePoint",
    category="microsoft", color="#038387", auth_type="oauth2", provider="microsoft", composio_toolkit="share_point",
    scopes=["Sites.Read.All", "Files.Read.All"], describe_account=describe_account,
    keywords=["sharepoint", "documentos", "intranet", "sitio"],
    setup_notes="Solo cuentas de trabajo o escuela. Sites.Read.All puede requerir el consentimiento de un "
                "administrador del tenant.",
    actions=actions(
        Action("search_sites", "Busca sitios de SharePoint por nombre.", "read",
               obj({"query": string()}), a.search_sites),
        Action("list_files", "Archivos y carpetas de la biblioteca de documentos de un sitio.", "read",
               obj({"site_id": string(), "path": string(), "limit": integer(minimum=1, maximum=200)}, ["site_id"]),
               a.list_files),
        Action("search_files", "Busca documentos en un sitio.", "read",
               obj({"site_id": string(), "query": string(), "limit": integer(minimum=1, maximum=100)},
                   ["site_id", "query"]), a.search_files),
        Action("get_file_text", "Contenido de texto de un archivo (máx. 1 MB).", "read",
               obj({"site_id": string(), "item_id": string()}, ["site_id", "item_id"]), a.get_file_text),
    ),
)
