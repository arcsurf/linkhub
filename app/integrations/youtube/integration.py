from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, array, integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="youtube",
    name="YouTube",
    description="Tu canal: estadísticas, videos y edición de título, descripción y privacidad",
    category="social",
    color="#FF0000",
    auth_type="oauth2",
    provider="google",
    scopes=["https://www.googleapis.com/auth/youtube"],
    describe_account=a.describe_account,
    keywords=["video", "canal", "youtube"],
    setup_notes="Habilitá la YouTube Data API v3. La cuota diaria por defecto es 10.000 unidades (un update "
                "cuesta 50).",
    actions=actions(
        Action("get_my_channel", "Datos y estadísticas de tu canal.", "read", EMPTY, a.get_my_channel),
        Action("list_my_videos", "Tus videos subidos (más recientes primero) con vistas y privacidad.", "read",
               obj({"max_results": integer(minimum=1, maximum=50), "page_token": string()}), a.list_my_videos),
        Action("update_video_metadata", "Cambia título, descripción, tags, categoría o privacidad de un video tuyo.",
               "write",
               obj({"video_id": string(), "title": string(), "description": string(), "tags": array(string()),
                    "category_id": string(), "privacy_status": string(enum=["public", "unlisted", "private"])},
                   ["video_id"]), a.update_video_metadata),
    ),
)
