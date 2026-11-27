"""Notion (integración pública con OAuth)."""

from app.sdk import Provider

PROVIDER = Provider(
    id="notion",
    name="Notion",
    authorize_url="https://api.notion.com/v1/oauth/authorize",
    token_url="https://api.notion.com/v1/oauth/token",
    developer_portal="https://www.notion.so/profile/integrations",
    client_auth="basic",
    token_format="json",
    extra_authorize_params={"owner": "user"},
    test_scopes=[],
    composio_domains=['api.notion.com'],
    setup_steps=[
        "En notion.so/profile/integrations creá una integración nueva de tipo 'Pública'.",
        "Completá los datos que pide (sitio, política de privacidad: podés usar la URL de LinkHub).",
        "En 'Redirect URIs' pegá la redirect URI de abajo.",
        "Copiá el OAuth client ID y el OAuth client secret.",
        "Al conectar, Notion te pide elegir qué páginas compartir con LinkHub: solo verá esas.",
    ],
)
