"""Reddit (OAuth 2.0, app tipo 'web app')."""

from app.sdk import Provider

PROVIDER = Provider(
    id="reddit",
    name="Reddit",
    authorize_url="https://www.reddit.com/api/v1/authorize",
    token_url="https://www.reddit.com/api/v1/access_token",
    developer_portal="https://www.reddit.com/prefs/apps",
    client_auth="basic",
    base_scopes=["identity"],
    extra_authorize_params={"duration": "permanent"},
    test_scopes=['identity'],
    setup_steps=[
        "En reddit.com/prefs/apps tocá 'create another app…' y elegí el tipo 'web app'.",
        "En 'redirect uri' pegá la redirect URI de abajo.",
        "El client ID es el texto corto debajo del nombre de la app; el secret aparece como 'secret'.",
        "Reddit exige respetar su política de uso de la API (registro de la app y User-Agent propio).",
    ],
)
