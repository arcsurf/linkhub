"""GitHub (OAuth App). Los tokens de una OAuth App no vencen; se revocan desde github.com/settings/applications."""

from app.sdk import Provider

PROVIDER = Provider(
    id="github",
    name="GitHub",
    authorize_url="https://github.com/login/oauth/authorize",
    token_url="https://github.com/login/oauth/access_token",
    developer_portal="https://github.com/settings/applications/new",
    base_scopes=["read:user"],
    extra_authorize_params={"allow_signup": "false"},
    test_scopes=['read:user'],
    composio_domains=['api.github.com'],
    setup_steps=[
        "En GitHub → Settings → Developer settings → OAuth Apps → New OAuth App.",
        "Homepage URL: la URL de LinkHub. Authorization callback URL: la redirect URI de abajo.",
        "Generá un client secret y copiá el Client ID y el secret.",
    ],
)
