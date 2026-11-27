"""LinkedIn (OAuth 2.0 + OpenID Connect)."""

from app.sdk import Provider

PROVIDER = Provider(
    id="linkedin",
    name="LinkedIn",
    authorize_url="https://www.linkedin.com/oauth/v2/authorization",
    token_url="https://www.linkedin.com/oauth/v2/accessToken",
    developer_portal="https://www.linkedin.com/developers/apps",
    token_probe_reliable=False,  # responde igual con credenciales verdaderas y falsas
    test_scopes=['openid', 'profile'],
    composio_domains=['api.linkedin.com'],
    setup_steps=[
        "En LinkedIn Developers creá una app (pide asociarla a una LinkedIn Page).",
        "Products: agregá 'Sign In with LinkedIn using OpenID Connect' y 'Share on LinkedIn'.",
        "Auth → Authorized redirect URLs: pegá la redirect URI de abajo.",
        "Copiá el Client ID y el Primary Client Secret.",
    ],
)
