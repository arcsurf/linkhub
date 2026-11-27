"""Google: una app OAuth en Google Cloud sirve para Gmail, Drive, Calendar, Sheets, Docs, Tasks y YouTube."""

from app.sdk import Provider

PROVIDER = Provider(
    id="google",
    name="Google",
    authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
    token_url="https://oauth2.googleapis.com/token",
    developer_portal="https://console.cloud.google.com/apis/credentials",
    base_scopes=["openid", "email", "profile"],
    # offline + consent: Google entrega refresh_token (los access_token duran 1 hora).
    extra_authorize_params={"access_type": "offline", "prompt": "consent", "include_granted_scopes": "true"},
    test_scopes=['openid', 'email'],
    composio_domains=['googleapis.com'],
    setup_steps=[
        "En Google Cloud Console creá un proyecto (o usá uno existente).",
        "APIs y servicios → Biblioteca: habilitá las APIs que vayas a usar (Gmail, Drive, Calendar, Sheets, "
        "Docs, Tasks, YouTube Data API v3).",
        "Pantalla de consentimiento de OAuth: tipo Externo, agregá tu email como usuario de prueba y después "
        "tocá 'Publicar app'. En modo prueba los refresh_token vencen a los 7 días.",
        "Credenciales → Crear credenciales → ID de cliente OAuth → Aplicación web.",
        "En 'URIs de redireccionamiento autorizados' pegá la redirect URI de abajo y copiá el Client ID y el Secret.",
    ],
)
