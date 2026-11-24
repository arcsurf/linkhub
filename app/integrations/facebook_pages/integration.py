from app.sdk import Action, Integration, actions
from app.sdk.schema import boolean, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="facebook_pages",
    name="Facebook Pages",
    description="Publicar y borrar posts en tus Páginas de Facebook",
    category="social",
    color="#0866FF",
    auth_type="oauth2",
    provider="meta",
    scopes=["pages_show_list", "pages_manage_posts", "pages_read_engagement"],
    finalize=a.finalize,
    describe_account=a.describe_account,
    keywords=["facebook", "fb", "página", "publicar", "meta"],
    setup_notes="Facebook solo permite publicar en Páginas que administrás, no en tu perfil personal. Para usarlo "
                "con cuentas que no tienen rol en la app, Meta exige revisar la app (App Review).",
    actions=actions(
        Action("list_pages", "Páginas que administrás (page_id para publicar). refresh=true vuelve a consultarlas.",
               "read", obj({"refresh": boolean()}), a.list_pages),
        Action("create_page_post", "Publica en una Página: texto (message), link o foto (image_url pública HTTPS).",
               "write",
               obj({"page_id": string(), "message": string(), "link": string(), "image_url": string()}, ["page_id"]),
               a.create_page_post),
        Action("delete_page_post", "Borra un post de una Página (post_id con formato <page_id>_<id>).", "delete",
               obj({"post_id": string(), "page_id": string()}, ["post_id"]), a.delete_page_post),
    ),
)
