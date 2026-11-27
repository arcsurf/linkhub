from app.sdk import Action, Integration, actions
from app.sdk.schema import integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="pinterest",
    name="Pinterest",
    description="Ver tus tableros y crear pines con imagen",
    category="social",
    color="#BD081C",
    auth_type="oauth2",
    provider="pinterest",
    composio_toolkit="pinterest",
    scopes=["boards:read", "pins:read", "pins:write"],
    describe_account=a.describe_account,
    keywords=["pin", "tablero", "imagen"],
    setup_notes="Con 'Trial access' Pinterest solo permite crear pines en su sandbox "
                "(LINKHUB_PINTEREST_API=https://api-sandbox.pinterest.com/v5). Pedí 'Standard access' para publicar.",
    actions=actions(
        Action("list_boards", "Tus tableros (board_id para crear pines).", "read",
               obj({"page_size": integer(minimum=1, maximum=250), "bookmark": string()}), a.list_boards),
        Action("create_pin", "Crea un pin con una imagen pública HTTPS.", "write",
               obj({"board_id": string(), "image_url": string(), "title": string(), "description": string(),
                    "link": string("URL de destino al tocar el pin"), "alt_text": string(),
                    "board_section_id": string()}, ["board_id", "image_url"]), a.create_pin),
        Action("delete_pin", "Borra un pin.", "delete", obj({"pin_id": string()}, ["pin_id"]), a.delete_pin),
    ),
)
