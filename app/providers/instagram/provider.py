"""Instagram Login (API de Instagram con inicio de sesión de Instagram). Separado de Meta/Facebook Login."""

from app.sdk import Provider

PROVIDER = Provider(
    id="instagram",
    name="Instagram",
    authorize_url="https://www.instagram.com/oauth/authorize",
    token_url="https://api.instagram.com/oauth/access_token",
    developer_portal="https://developers.facebook.com/apps",
    scope_separator=",",
    extra_authorize_params={"enable_fb_login": "0", "force_authentication": "1"},
    test_scopes=['instagram_business_basic'],
    setup_steps=[
        "Pasá tu cuenta de Instagram a profesional (Empresa o Creador).",
        "En developers.facebook.com creá una app y agregá el producto Instagram → 'API setup with Instagram login'.",
        "Copiá el Instagram App ID y el Instagram App Secret (no los de la app de Facebook).",
        "En 'Business login settings → OAuth redirect URIs' pegá la redirect URI de abajo (Meta exige HTTPS).",
        "Mientras la app esté en desarrollo, agregá tu cuenta como Instagram tester y aceptá la invitación.",
    ],
)
