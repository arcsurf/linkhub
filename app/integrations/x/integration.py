from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, boolean, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="x",
    name="X (Twitter)",
    description="Publicar, responder, citar y borrar posts",
    category="social",
    color="#000000",
    auth_type="oauth2",
    provider="x",
    scopes=["tweet.write"],
    describe_account=a.describe_account,
    keywords=["twitter", "tweet", "post", "publicar"],
    setup_notes="El plan Free de la API de X tiene un cupo mensual de posts muy bajo; si se agota, X responde 429.",
    actions=actions(
        Action("get_me", "Tu usuario, nombre y métricas públicas.", "read", EMPTY, a.get_me),
        Action("create_post", "Publica un post (máx. 280 caracteres). reply_to_id responde; quote_id cita.",
               "write", obj({"text": string(), "reply_to_id": string(), "quote_id": string(),
                             "allow_long": boolean("Saltear el límite de 280 (cuentas Premium)")}, ["text"]),
               a.create_post),
        Action("delete_post", "Borra un post tuyo.", "delete", obj({"post_id": string()}, ["post_id"]), a.delete_post),
    ),
)
