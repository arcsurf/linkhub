from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, array, integer, obj, string

from . import actions as a

_PROJECT = string("Id numérico o ruta del proyecto (grupo/proyecto)")

INTEGRATION = Integration(
    id="gitlab", name="GitLab", description="Proyectos, issues y merge requests de GitLab",
    category="developer", color="#FC6D26", auth_type="oauth2", provider="gitlab", composio_toolkit="gitlab", scopes=["api"],
    describe_account=a.describe_account, keywords=["repo", "issue", "merge request", "código", "ci"],
    actions=actions(
        Action("get_me", "Tu usuario de GitLab.", "read", EMPTY, a.get_me),
        Action("list_projects", "Proyectos en los que participás (actividad reciente primero).", "read",
               obj({"search": string(), "limit": integer(minimum=1, maximum=100)}), a.list_projects),
        Action("list_issues", "Issues de un proyecto.", "read",
               obj({"project": _PROJECT, "state": string(enum=["opened", "closed", "all"]),
                    "limit": integer(minimum=1, maximum=100)}, ["project"]), a.list_issues),
        Action("create_issue", "Crea un issue.", "write",
               obj({"project": _PROJECT, "title": string(), "description": string(), "labels": array(string())},
                   ["project", "title"]), a.create_issue),
        Action("list_merge_requests", "Merge requests de un proyecto.", "read",
               obj({"project": _PROJECT, "state": string(enum=["opened", "merged", "closed", "all"]),
                    "limit": integer(minimum=1, maximum=100)}, ["project"]), a.list_merge_requests),
    ),
)
