from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, boolean, integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="trello", name="Trello", description="Tableros, listas y tarjetas: ver, crear, mover y comentar",
    category="productivity", color="#0052CC", auth_type="oauth2", provider="trello",
    describe_account=a.describe_account, keywords=["kanban", "tablero", "tarjeta", "tareas", "proyecto"],
    actions=actions(
        Action("list_boards", "Tus tableros abiertos.", "read", EMPTY, a.list_boards),
        Action("list_lists", "Listas (columnas) de un tablero.", "read",
               obj({"board_id": string()}, ["board_id"]), a.list_lists),
        Action("list_cards", "Tarjetas de una lista o de todo un tablero.", "read",
               obj({"board_id": string(), "list_id": string(), "limit": integer(minimum=1, maximum=500)}),
               a.list_cards),
        Action("create_card", "Crea una tarjeta en una lista. due en ISO 8601.", "write",
               obj({"list_id": string(), "name": string(), "desc": string(), "due": string(), "top": boolean()},
                   ["list_id", "name"]), a.create_card),
        Action("move_card", "Mueve una tarjeta a otra lista.", "write",
               obj({"card_id": string(), "list_id": string()}, ["card_id", "list_id"]), a.move_card),
        Action("add_comment", "Agrega un comentario a una tarjeta.", "write",
               obj({"card_id": string(), "text": string()}, ["card_id", "text"]), a.add_comment),
    ),
)
