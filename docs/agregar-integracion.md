# Cómo agregar una integración

Cada app vive en su propia carpeta dentro de `app/integrations/`. No hay que tocar el núcleo, el panel ni el
servidor MCP: el registro (`app/core/registry.py`) descubre la carpeta al arrancar, la valida y la publica.

Regla de producto: **las apps se conectan iniciando sesión en el proveedor (OAuth)**. El panel no tiene formularios
para pegar API keys ni tokens. Si una app solo ofrece API keys, no entra hasta que tenga OAuth.

## 1. ¿Necesita un proveedor OAuth nuevo?

Si la app usa un proveedor que ya existe (Google, Microsoft, Meta…), saltá al paso 2: reutiliza la app OAuth que el
usuario ya configuró.

Si es un proveedor nuevo, creá `app/providers/<proveedor>/`. Sus credenciales las pone quien opera LinkHub en
`LINKHUB_<PROVEEDOR>_CLIENT_ID` / `LINKHUB_<PROVEEDOR>_CLIENT_SECRET`: el panel nunca pide credenciales, el usuario
solo inicia sesión.

```python
# app/providers/notion/provider.py
from app.sdk import Provider

PROVIDER = Provider(
    id="notion",                                  # = nombre de la carpeta
    name="Notion",
    authorize_url="https://api.notion.com/v1/oauth/authorize",
    token_url="https://api.notion.com/v1/oauth/token",
    developer_portal="https://www.notion.so/my-integrations",
    client_auth="basic",                          # "body" (por defecto) o "basic"
    token_format="form",                          # "form" (por defecto) o "json"
    pkce=False,
    extra_authorize_params={"owner": "user"},
    setup_steps=["Creá una integración pública…", "Pegá la redirect URI…"],
)
```

```python
# app/providers/notion/__init__.py
from .provider import PROVIDER
```

Si varias integraciones del proveedor comparten código (por ejemplo, obtener el usuario), ponelo en
`app/providers/<proveedor>/common.py`, como `google/common.py` o `microsoft/common.py`.

El refresh token estándar (`grant_type=refresh_token`) ya está resuelto. Solo hace falta `refresh=` o `finalize=`
si el proveedor hace algo distinto (como Instagram, que canjea por un token de larga duración).

## 2. Crear la carpeta de la integración

```
app/integrations/notion/
  __init__.py        from .integration import INTEGRATION
  integration.py     metadatos + lista de acciones
  actions.py         handlers async
  icon.svg           opcional (si falta, se dibuja un monograma con `color`)
```

```python
# actions.py
from typing import Any
from app.sdk import ActionContext
from app.sdk.http import call, require

API = "https://api.notion.com/v1"
HEADERS = {"Notion-Version": "2022-06-28"}

async def search(ctx: ActionContext, data: dict[str, Any]) -> dict[str, Any]:
    res = await call(ctx, "POST", f"{API}/search", "Notion", headers=HEADERS, json={"query": data.get("query", "")})
    return {"results": [{"id": r["id"], "type": r["object"]} for r in res.get("results", [])]}
```

```python
# integration.py
from app.sdk import Action, Integration, actions
from app.sdk.schema import obj, string
from . import actions as a

INTEGRATION = Integration(
    id="notion",                       # = nombre de la carpeta
    name="Notion",
    description="Buscar y crear páginas",
    category="productivity",           # google | microsoft | social | productivity | developer | other
    color="#000000",
    auth_type="oauth2",                # el panel solo conecta por OAuth (inicio de sesión)
    provider="notion",
    scopes=[],
    keywords=["notas", "wiki"],        # mejoran el buscador del panel y linkhub_search
    actions=actions(
        Action("search", "Busca páginas y bases por texto.", "read",
               obj({"query": string()}), a.search),
    ),
)
```

Reglas que valida el registro al arrancar:

- `id` igual al nombre de la carpeta (minúsculas, números y `_`).
- `provider` existe en `app/providers/`.
- Cada acción tiene un `input_schema` de tipo objeto, y todos sus `required` están en `properties`.
- `side_effect`: `read`, `write` o `delete`. Las dos últimas exigen `confirm=true` desde el cliente MCP.

Convenciones para las acciones:

- Usá `app.sdk.http.call()`: agrega el Bearer y convierte los 401 en `AuthExpired` (la conexión pasa a "reconectar")
  y los demás errores en `ActionError` con el cuerpo real de la API.
- Validá el input con mensajes claros (`ActionError("…")`): los lee el modelo que llama a la herramienta.
- Devolvé solo los campos útiles, no la respuesta cruda completa.
- Definí `describe_account` para que el panel muestre qué cuenta quedó conectada.

## 3. Tests

Agregá un test en `tests/integrations/test_actions.py` (o en un archivo propio) usando el router de APIs falsas:

```python
async def test_notion_search(ihub, api):
    connect(ihub, "notion")
    api.add("POST", "https://api.notion.com/v1/search", {"results": [{"id": "p1", "object": "page"}]})
    out = await ihub.execute("notion", "search", {"query": "ideas"})
    assert out["output"]["results"][0]["id"] == "p1"
```

`tests/test_core.py::test_registry_is_valid_and_complete` carga todo el registro, así que un error de definición
rompe CI.

## 4. Quitarla de "Pronto"

Si estaba en `app/integrations/_catalog.py`, deja de aparecer como planificada en cuanto existe la carpeta con el
mismo id. Podés borrar la línea, y mover el ícono de `_icons/<id>.svg` a `icon.svg` dentro de la carpeta.
