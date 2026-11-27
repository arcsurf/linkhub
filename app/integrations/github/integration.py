from app.sdk import Action, Integration, actions
from app.sdk.schema import EMPTY, array, integer, obj, string

from . import actions as a

INTEGRATION = Integration(
    id="github",
    name="GitHub",
    description="Repositorios e issues de tu cuenta",
    category="developer",
    color="#181717",
    auth_type="oauth2",
    provider="github",
    composio_toolkit="github",
    scopes=["repo"],
    describe_account=a.describe_account,
    keywords=["repo", "issue", "código"],
    setup_notes="El scope 'repo' da acceso a tus repos privados (GitHub no ofrece un scope más chico para issues).",
    actions=actions(
        Action("get_me", "Usuario dueño del token.", "read", EMPTY, a.get_me),
        Action("list_repos", "Lista tus repositorios (más recientes primero).", "read",
               obj({"per_page": integer(), "page": integer(),
                    "sort": string(enum=["updated", "created", "pushed", "full_name"])}), a.list_repos),
        Action("list_issues", "Issues de un repo (sin PRs).", "read",
               obj({"repo": string("dueño/nombre"), "state": string(enum=["open", "closed", "all"])}, ["repo"]),
               a.list_issues),
        Action("create_issue", "Crea un issue en dueño/nombre.", "write",
               obj({"repo": string("dueño/nombre"), "title": string(), "body": string(),
                    "labels": array(string()), "assignees": array(string())}, ["repo", "title"]),
               a.create_issue),
    ),
)
