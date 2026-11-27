from app.providers.microsoft.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, boolean, integer, obj, string

from . import actions as a

_LIST = string("Id de la lista (la predeterminada si se omite)")

INTEGRATION = Integration(
    id="microsoft_todo",
    name="Microsoft To Do",
    description="Tareas de Microsoft To Do: ver, crear y completar",
    category="microsoft",
    color="#2564CF",
    auth_type="oauth2",
    provider="microsoft",
    composio_toolkit="microsoft_todo",
    scopes=["Tasks.ReadWrite"],
    describe_account=describe_account,
    keywords=["tareas", "todo", "pendientes"],
    actions=actions(
        Action("list_task_lists", "Tus listas de tareas.", "read", EMPTY, a.list_task_lists),
        Action("list_tasks", "Tareas pendientes de una lista.", "read",
               obj({"list_id": _LIST, "include_completed": boolean(), "top": integer(minimum=1, maximum=100)}),
               a.list_tasks),
        Action("create_task", "Crea una tarea. due en AAAA-MM-DD o ISO 8601.", "write",
               obj({"title": string(), "body": string(), "due": string(), "time_zone": string(),
                    "importance": string(enum=["low", "normal", "high"]), "list_id": _LIST}, ["title"]),
               a.create_task),
        Action("complete_task", "Marca una tarea como completada.", "write",
               obj({"task_id": string(), "list_id": _LIST}, ["task_id"]), a.complete_task),
    ),
)
