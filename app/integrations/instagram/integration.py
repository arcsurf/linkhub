from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, array, boolean, number, obj, string

from . import actions as a

_CAPTION = string(f"Texto del post (máx. {a.CAPTION_MAX} caracteres, {a.HASHTAG_MAX} hashtags). "
                  "Los links no son clicables.")

INTEGRATION = Integration(
    id="instagram",
    name="Instagram",
    description="Publicar fotos y carruseles en una cuenta profesional de Instagram",
    category="social",
    color="#E4405F",
    auth_type="oauth2",
    provider="instagram",
    scopes=["instagram_business_basic", "instagram_business_content_publish"],
    finalize=a.finalize,
    refresh=a.refresh,
    refresh_before_seconds=7 * 24 * 3600,
    describe_account=a.describe_account,
    keywords=["foto", "carrusel", "publicar", "ig"],
    setup_notes="Meta descarga las imágenes desde una URL pública HTTPS: no puede leer archivos de tu red local.",
    actions=actions(
        Action("get_user_info", "Datos de tu cuenta profesional: user_id, username, tipo, seguidores.", "read",
               EMPTY, a.get_user_info),
        Action("get_ig_user_content_publishing_limit", "Cuántas publicaciones usaste del cupo de 24 h.", "read",
               EMPTY, a.publishing_limit),
        Action(
            "post_ig_user_media",
            "Paso 1: crea un contenedor de foto (image_url pública HTTPS + caption) o de carrusel (children = "
            "creation_ids creados con is_carousel_item=true). No publica nada todavía.",
            "write",
            obj({"image_url": string(), "caption": _CAPTION, "alt_text": string(),
                 "is_carousel_item": boolean(), "children": array(string())}),
            a.create_media,
        ),
        Action(
            "post_ig_user_media_publish",
            "Paso 2: publica un contenedor. Espera a que esté FINISHED. Si falla, reintentá con el MISMO creation_id "
            "(nunca crees otro contenedor, eso publica dos veces).",
            "write",
            obj({"creation_id": string(), "max_wait_seconds": number()}, ["creation_id"]),
            a.publish_media,
        ),
        Action("publish_photo", "Atajo: crea el contenedor y publica una foto en un solo paso.", "write",
               obj({"image_url": string(), "caption": _CAPTION, "alt_text": string()}, ["image_url", "caption"]),
               a.publish_photo),
    ),
)
