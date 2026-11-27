from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, array, boolean, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="linkedin",
    name="LinkedIn",
    description="Publicar y borrar posts en tu perfil personal de LinkedIn",
    category="social",
    color="#0A66C2",
    auth_type="oauth2",
    provider="linkedin",
    composio_toolkit="linkedin",
    scopes=["openid", "profile", "email", "w_member_social"],
    describe_account=a.describe_account,
    keywords=["post", "publicar", "red profesional"],
    setup_notes="La app necesita los productos 'Sign In with LinkedIn using OpenID Connect' y 'Share on LinkedIn'.",
    actions=actions(
        Action("get_my_info", "Devuelve tu id de LinkedIn y el author URN (urn:li:person:<id>) necesario para publicar.",
               "read", EMPTY, a.get_my_info),
        Action(
            "create_linked_in_post",
            "Publica un post en el feed con tu perfil personal. 'author' debe ser el author_urn de get_my_info. "
            "Los #hashtags del texto se convierten en hashtags reales y se escapan los caracteres reservados. "
            "Imágenes opcionales en images[] con 'url' pública o nombre de archivo en LINKHUB_DATA_DIR/media. "
            "O bien article={source: URL} para mostrar la tarjeta del link de la fuente con su imagen "
            "(título, descripción y miniatura se toman de la página si no se pasan). images y article se excluyen.",
            "write",
            obj({
                "author": string("urn:li:person:<id> de get_my_info"),
                "commentary": string("Texto del post"),
                "visibility": string(enum=["PUBLIC", "CONNECTIONS", "LOGGED_IN"]),
                "lifecycleState": string(enum=["PUBLISHED", "DRAFT"]),
                "isReshareDisabledByAuthor": boolean(),
                "images": array(obj({"url": string(), "alt": string()})),
                "article": obj({
                    "source": string("URL de la fuente"),
                    "title": string("Opcional: si falta, og:title"),
                    "description": string("Opcional: si falta, og:description"),
                    "thumbnail_url": string("Opcional: si falta, og:image de la fuente"),
                }, ["source"]),
                "raw_little_text": boolean("true si commentary ya viene escapado"),
            }, ["author", "commentary"]),
            a.create_post,
            preconditions=["get_my_info"],
        ),
        Action("delete_post", "Borra un post propio por su URN (urn:li:share:… o urn:li:ugcPost:…).", "delete",
               obj({"post_urn": string()}, ["post_urn"]), a.delete_post),
    ),
)
