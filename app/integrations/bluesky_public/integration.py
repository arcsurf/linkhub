from app.sdk import Action, Integration, actions
from app.sdk.schema import integer, obj, string

from . import actions as a

_HANDLE = string("Handle, p. ej. bsky.app o usuario.bsky.social")

INTEGRATION = Integration(
    id="bluesky_public",
    name="Bluesky (público)",
    description="Perfiles y posts públicos de Bluesky",
    category="public",
    color="#1185FE",
    auth_type="none",
    keywords=["bluesky", "bsky", "red social", "posts", "atproto"],
    actions=actions(
        Action("get_profile", "Perfil público: nombre, bio y contadores.", "read",
               obj({"handle": _HANDLE}, ["handle"]), a.get_profile),
        Action("get_author_feed", "Últimos posts de una cuenta (sin respuestas).", "read",
               obj({"handle": _HANDLE, "limit": integer(minimum=1, maximum=100)}, ["handle"]), a.get_author_feed),
    ),
)
