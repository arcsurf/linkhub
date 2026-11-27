"""Dropbox (OAuth 2 con tokens de corta duración y refresh token)."""

from app.sdk import Provider

PROVIDER = Provider(
    id="dropbox",
    name="Dropbox",
    authorize_url="https://www.dropbox.com/oauth2/authorize",
    token_url="https://api.dropboxapi.com/oauth2/token",
    developer_portal="https://www.dropbox.com/developers/apps",
    base_scopes=["account_info.read"],
    extra_authorize_params={"token_access_type": "offline"},
    test_scopes=["account_info.read"],
    composio_domains=['api.dropboxapi.com', 'content.dropboxapi.com'],
    setup_steps=[
        "En dropbox.com/developers/apps tocá 'Create app' → 'Scoped access' → 'Full Dropbox'.",
        "Permissions: marcá account_info.read, files.metadata.read, files.content.read y files.content.write "
        "y tocá 'Submit'.",
        "Settings → OAuth 2 → Redirect URIs: agregá la redirect URI de abajo.",
        "Copiá el App key (Client ID) y el App secret.",
    ],
)
