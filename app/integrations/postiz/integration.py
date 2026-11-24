from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, array, boolean, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="postiz",
    name="Postiz",
    description="Programar publicaciones en los canales conectados a Postiz",
    category="social",
    color="#612BD3",
    auth_type="oauth2",
    provider="postiz",
    describe_account=a.describe_account,
    keywords=["programar", "scheduler", "redes", "calendario editorial"],
    setup_notes="Funciona con Postiz Cloud o con una instancia propia (LINKHUB_POSTIZ_FRONTEND_URL y "
                "LINKHUB_POSTIZ_API_URL).",
    actions=actions(
        Action("list_integrations", "Canales conectados en Postiz (channel_ids para publicar).", "read", EMPTY,
               a.list_integrations),
        Action("create_post", "Publica ya, programa (date ISO 8601 UTC) o guarda como borrador en uno o más canales. "
               "settings depende de cada red (ver docs de Postiz).", "write",
               obj({"channel_ids": array(string()), "content": string(), "mode": string(enum=["now", "schedule", "draft"]),
                    "date": string(fmt="date-time"), "image_urls": array(string()), "short_link": boolean(),
                    "settings": obj()}, ["channel_ids", "content"]), a.create_post),
    ),
)
