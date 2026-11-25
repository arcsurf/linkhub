"""Meta (Facebook Login): publicar en Páginas de Facebook."""

import os

from app.sdk import Provider

GRAPH_VERSION = os.environ.get("LINKHUB_FB_GRAPH_VERSION", "v23.0")

PROVIDER = Provider(
    id="meta",
    name="Meta (Facebook)",
    authorize_url=f"https://www.facebook.com/{GRAPH_VERSION}/dialog/oauth",
    token_url=f"https://graph.facebook.com/{GRAPH_VERSION}/oauth/access_token",
    developer_portal="https://developers.facebook.com/apps",
    scope_separator=",",
    test_scopes=['public_profile'],
    setup_steps=[
        "En developers.facebook.com creá una app de tipo 'Business' (o 'Otro' → Business).",
        "Agregá el producto 'Inicio de sesión con Facebook para empresas' (o 'Facebook Login').",
        "En la configuración del login pegá la redirect URI de abajo en 'URI de redireccionamiento de OAuth válidos'.",
        "Configuración → Básica: copiá el identificador de la app y la clave secreta.",
        "Mientras la app esté en modo desarrollo solo funciona con cuentas que tengan un rol en la app.",
    ],
)
