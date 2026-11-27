"""GitLab (gitlab.com o una instancia propia con LINKHUB_GITLAB_URL)."""

import os

from app.sdk import Provider

BASE = os.environ.get("LINKHUB_GITLAB_URL", "https://gitlab.com").rstrip("/")

PROVIDER = Provider(
    id="gitlab",
    name="GitLab",
    authorize_url=f"{BASE}/oauth/authorize",
    token_url=f"{BASE}/oauth/token",
    developer_portal=f"{BASE}/-/user_settings/applications",
    pkce=True,
    base_scopes=["read_user"],
    test_scopes=["read_user"],
    composio_domains=['gitlab.com'],
    setup_steps=[
        "En GitLab → Preferences → Applications tocá 'Add new application'.",
        "Redirect URI: la de abajo. Marcá 'Confidential' y los scopes api y read_user.",
        "Copiá el Application ID (Client ID) y el Secret.",
        "Para una instancia propia, definí LINKHUB_GITLAB_URL (por ejemplo https://gitlab.miempresa.com).",
    ],
)
