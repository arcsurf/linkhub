from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, boolean, integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="reddit",
    name="Reddit",
    description="Publicar posts de texto o link y ver tus publicaciones",
    category="social",
    color="#FF4500",
    auth_type="oauth2",
    provider="reddit",
    scopes=["submit", "read", "history", "edit"],
    describe_account=a.describe_account,
    keywords=["subreddit", "post", "foro"],
    setup_notes="Cada subreddit tiene sus reglas (flair obligatorio, karma mínimo, sin links…). Si Reddit rechaza "
                "el post, el error lo explica.",
    actions=actions(
        Action("get_me", "Tu usuario y karma.", "read", EMPTY, a.get_me),
        Action("submit_post", "Publica en un subreddit: text para post de texto o url para link.", "write",
               obj({"subreddit": string("Nombre sin r/"), "title": string(), "text": string(), "url": string(),
                    "flair_id": string(), "nsfw": boolean(), "spoiler": boolean(), "send_replies": boolean()},
                   ["subreddit", "title"]), a.submit_post),
        Action("list_my_posts", "Tus posts recientes con puntaje y comentarios.", "read",
               obj({"limit": integer(minimum=1, maximum=100), "sort": string(enum=["new", "top", "hot"])}),
               a.list_my_posts),
        Action("delete_post", "Borra un post tuyo (fullname t3_<id>).", "delete",
               obj({"fullname": string()}, ["fullname"]), a.delete_post),
    ),
)
