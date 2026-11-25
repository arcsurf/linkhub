"""Postiz (OAuth 2.0 de la API pública). Los tokens no vencen; se revocan en Postiz → Settings → Approved Apps.

Para una instancia propia: LINKHUB_POSTIZ_FRONTEND_URL (pantalla de autorización) y LINKHUB_POSTIZ_API_URL (backend).
"""

import os

from app.sdk import Provider

FRONTEND = os.environ.get("LINKHUB_POSTIZ_FRONTEND_URL", "https://platform.postiz.com").rstrip("/")
BACKEND = os.environ.get("LINKHUB_POSTIZ_API_URL", "https://api.postiz.com").rstrip("/")

PROVIDER = Provider(
    id="postiz",
    name="Postiz",
    authorize_url=f"{FRONTEND}/oauth/authorize",
    token_url=f"{BACKEND}/oauth/token",
    developer_portal=f"{FRONTEND}/settings",
    token_format="json",
    send_redirect_uri=False,   # Postiz usa la redirect URL registrada en la app
    test_scopes=[],
    setup_steps=[
        "En Postiz → Settings → Developers → OAuth Apps creá una app.",
        "Redirect URL: la redirect URI de abajo.",
        "Copiá el Client ID (pca_…) y el Client Secret (pcs_…, se muestra una sola vez).",
    ],
)
