from app.providers.google.common import describe_account
from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, boolean, integer, obj, string

from . import actions as a

_LIST = string("Id de la lista ('@default' por defecto)")

INTEGRATION = Integration(
    id="google_tasks",
    name="Google Tasks",
    description="Listas de tareas: ver, crear y completar",
    category="google",
    color="#2684FC",
    auth_type="oauth2",
    provider="google",
    composio_toolkit="googletasks",
    scopes=["https://www.googleapis.com/auth/tasks"],
    describe_account=describe_account,
    keywords=["tareas", "todo", "pendientes"],
    setup_notes="Habilitá la Google Tasks API en tu proyecto de Google Cloud.",
    actions=actions(
        Action("list_task_lists", "Tus listas de tareas.", "read", EMPTY, a.list_task_lists),
        Action("list_tasks", "Tareas de una lista (pendientes por defecto).", "read",
               obj({"tasklist_id": _LIST, "show_completed": boolean(), "due_max": string(fmt="date-time"),
                    "max_results": integer(minimum=1, maximum=100)}), a.list_tasks),
        Action("create_task", "Crea una tarea. due en AAAA-MM-DD.", "write",
               obj({"title": string(), "notes": string(), "due": string(), "tasklist_id": _LIST}, ["title"]),
               a.create_task),
        Action("complete_task", "Marca una tarea como completada.", "write",
               obj({"task_id": string(), "tasklist_id": _LIST}, ["task_id"]), a.complete_task),
    ),
)
