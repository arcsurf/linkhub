"""Pinterest (API v5)."""

from app.sdk import Provider

PROVIDER = Provider(
    id="pinterest",
    name="Pinterest",
    authorize_url="https://www.pinterest.com/oauth/",
    token_url="https://api.pinterest.com/v5/oauth/token",
    developer_portal="https://developers.pinterest.com/apps/",
    client_auth="basic",
    scope_separator=",",
    base_scopes=["user_accounts:read"],
    test_scopes=['user_accounts:read'],
    composio_domains=['api.pinterest.com'],
    setup_steps=[
        "En developers.pinterest.com/apps conectá tu cuenta y creá una app (requiere una cuenta business).",
        "Pedí acceso a la API: al principio la app queda con 'Trial access' (solo pines en sandbox o propios).",
        "En 'Redirect URIs' agregá la redirect URI de abajo.",
        "Copiá el App ID y el App secret key.",
    ],
)
