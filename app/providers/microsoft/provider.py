"""Microsoft: una app en Microsoft Entra sirve para Outlook, OneDrive, Excel y To Do (Microsoft Graph)."""

from app.sdk import Provider

PROVIDER = Provider(
    id="microsoft",
    name="Microsoft",
    authorize_url="https://login.microsoftonline.com/common/oauth2/v2.0/authorize",
    token_url="https://login.microsoftonline.com/common/oauth2/v2.0/token",
    developer_portal="https://entra.microsoft.com/#view/Microsoft_AAD_RegisteredApps/ApplicationsListBlade",
    base_scopes=["offline_access", "User.Read"],
    extra_authorize_params={"response_mode": "query", "prompt": "select_account"},
    token_probe_reliable=False,
    test_scopes=['User.Read'],
    composio_domains=['graph.microsoft.com'],
    setup_steps=[
        "En Microsoft Entra → Registros de aplicaciones → Nuevo registro.",
        "Tipos de cuenta: 'Cuentas en cualquier directorio organizativo y cuentas personales de Microsoft'.",
        "URI de redirección: plataforma Web, pegá la redirect URI de abajo.",
        "Certificados y secretos → Nuevo secreto de cliente: copiá el VALOR (no el ID). Vence según lo que elijas.",
        "Copiá el 'Id. de aplicación (cliente)'. Los permisos de Graph se piden al conectar cada app.",
    ],
)
