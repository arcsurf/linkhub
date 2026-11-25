"""X (Twitter) con OAuth 2.0 + PKCE."""

from app.sdk import Provider

PROVIDER = Provider(
    id="x",
    name="X (Twitter)",
    authorize_url="https://x.com/i/oauth2/authorize",
    token_url="https://api.x.com/2/oauth2/token",
    developer_portal="https://developer.x.com/en/portal/dashboard",
    client_auth="basic",
    pkce=True,
    base_scopes=["users.read", "tweet.read", "offline.access"],
    test_scopes=['users.read', 'tweet.read'],
    setup_steps=[
        "En developer.x.com creá un proyecto y una app (el plan Free permite publicar con límites mensuales).",
        "User authentication settings: activá OAuth 2.0, tipo 'Web App, Automated App or Bot' (cliente confidencial)"
        " y permisos 'Read and write'.",
        "En 'Callback URI / Redirect URL' pegá la redirect URI de abajo.",
        "Copiá el OAuth 2.0 Client ID y el Client Secret (no las API keys de OAuth 1.0a).",
    ],
)
