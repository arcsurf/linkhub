from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="threads", name="Threads", description="Publicar texto o imágenes en Threads y ver tus posts",
    category="social", color="#000000", auth_type="oauth2", provider="threads",
    scopes=["threads_content_publish", "threads_delete"], describe_account=a.describe_account,
    keywords=["threads", "meta", "post", "publicar", "instagram"],
    setup_notes="Las imágenes tienen que estar en una URL pública HTTPS. Máximo 500 caracteres por post.",
    actions=actions(
        Action("get_profile", "Tu perfil de Threads.", "read", EMPTY, a.get_profile),
        Action("create_post", "Publica un post de texto o con imagen (reply_to_id para responder).", "write",
               obj({"text": string(), "image_url": string(), "reply_to_id": string()}), a.create_post),
        Action("list_my_posts", "Tus posts recientes.", "read",
               obj({"limit": integer(minimum=1, maximum=100)}), a.list_my_posts),
        Action("delete_post", "Borra un post tuyo.", "delete", obj({"post_id": string()}, ["post_id"]), a.delete_post),
    ),
)
