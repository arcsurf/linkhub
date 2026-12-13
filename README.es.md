# LinkHub

[English](README.md) · **Español**

Hub de integraciones **auto-hospedado**. Expone un **servidor MCP** (streamable HTTP) que Hermes, Claude Code o
cualquier cliente MCP usan para trabajar con Gmail, Drive, Calendar, Outlook, LinkedIn, Instagram, X y muchas apps
más. Las credenciales quedan **en tu infraestructura**, cifradas, y nunca pasan por un tercero.

Hoy corre en una VM de Proxmox con SQLite. Está diseñado para pasar a la nube sin reescribir nada: PostgreSQL,
varias réplicas sin estado y multi-tenant desde el modelo de datos.

![Panel de conexiones de LinkHub](docs/img/conexiones.png)

## Qué incluye

- **Servidor MCP** en `/mcp`, protegido con API key. Herramientas con prefijo `linkhub_`: `list_integrations`,
  `search`, `get_integration`, `get_connection`, `connect_app`, `list_actions`, `get_action`, `execute` y
  `get_execution`.
- **Panel web**:
  - **Conexiones**: catálogo por sección (Google, Microsoft, Redes sociales…), con buscador (Ctrl+K) y estado de
    cada app.
  - **Instalar**: recetas listas para copiar para 18 clientes MCP (ver [Clientes MCP](#clientes-mcp)) y gestión de
    API keys.
  - **Registros**: historial de ejecuciones con filtros.
  - **Datos públicos**: conectores que no requieren cuenta (clima, Wikipedia, cotizaciones, papers…).
  - **Configuración**: las apps OAuth de cada proveedor (client ID y secret, cifrados).
- **Seguridad**:
  - Las credenciales se cifran con Fernet y se pueden rotar las claves.
  - Las API keys se guardan hasheadas.
  - Las escrituras y los borrados exigen `confirm=true`, e `idempotency_key` evita duplicar publicaciones.
  - Los `state` de OAuth son de un solo uso y se usa PKCE donde el proveedor lo soporta.
  - CSRF, CSP estricta y bloqueo del login tras 5 intentos fallidos.
- **Renovación automática de tokens** (refresh tokens de Google, Microsoft, X, Reddit, Pinterest; token largo de
  Instagram).
- **Panel en 7 idiomas** (ver [Idiomas](#idiomas)).

## Idiomas

El panel está disponible en estos idiomas. El inglés es el idioma principal y el que se usa si no se elige otro.

| Código | Idioma |
|---|---|
| `en` | English (inglés, principal) |
| `es` | Español |
| `de` | Deutsch (alemán) |
| `fr` | Français (francés) |
| `sv` | Svenska (sueco) |
| `zh` | 中文 (chino simplificado) |
| `ja` | 日本語 (japonés) |

- **Cada usuario elige su idioma** con el selector de la barra lateral, desde **Mi cuenta → Idioma** o en la pantalla
  de ingreso. Se guarda en una cookie del navegador, así que también vale antes de ingresar.
- **Idioma por defecto de la instalación**: `LINKHUB_LANGUAGE=es` (o `de`, `fr`, `sv`, `zh`, `ja`) en el `.env`. Sin
  esa variable, el panel arranca en inglés.
- **Qué se traduce**: toda la interfaz del panel (menús, pantallas, botones, avisos y errores de formularios, y las
  recetas de los clientes MCP). Los nombres y descripciones de las integraciones y de sus acciones, los pasos para
  crear cada app OAuth y algunos mensajes técnicos de los proveedores todavía se muestran en su idioma original.
- **Cómo funciona**: los textos se escriben en inglés en las plantillas (`_("…")`) y en Python (`N_("…")`); ese texto
  es la clave en `app/web/locales/<idioma>.json`. Si falta una traducción, se muestra en inglés.
  `python scripts/i18n_keys.py --check` lista las claves que faltan o sobran en cada idioma y avisa si una
  traducción perdió un `{parámetro}` o una etiqueta HTML. Los tests corren el mismo chequeo.

## Clientes MCP

LinkHub expone un servidor MCP (streamable HTTP) en `<LINKHUB_BASE_URL>/mcp`. Cada cliente se autentica con una API
key en el header `x-linkhub-api-key` (también se acepta `Authorization: Bearer`). La pantalla **Instalar** del panel
trae la configuración lista para copiar de cada uno, con la URL y la API key ya puestas:

| Cliente | Tipo | Dónde va la configuración |
|---|---|---|
| Hermes Agent | Agente | `~/.hermes/config.yaml`, bajo `mcp_servers` |
| Claude Code | Terminal | `claude mcp add --transport http --scope user linkhub …` |
| Claude Desktop | Escritorio | `claude_desktop_config.json`, a través del puente `mcp-remote` (Node.js 18+) |
| Cursor | Editor/IDE | `~/.cursor/mcp.json` (global) o `.cursor/mcp.json` (proyecto) |
| VS Code (GitHub Copilot) | Editor/IDE | `.vscode/mcp.json` o `code --add-mcp …` |
| Windsurf | Editor/IDE | `~/.codeium/windsurf/mcp_config.json` (usa `serverUrl`) |
| OpenAI Codex (CLI e IDE) | Terminal | `~/.codex/config.toml` |
| Gemini CLI | Terminal | `~/.gemini/settings.json` (usa `httpUrl`) o `gemini mcp add …` |
| Zed | Editor/IDE | `~/.config/zed/settings.json`, dentro de `context_servers` |
| Cline | Editor/IDE | `cline_mcp_settings.json` (`type: streamableHttp`) |
| Roo Code | Editor/IDE | `.roo/mcp.json` o la configuración global de MCP |
| Continue | Editor/IDE | `.continue/mcpServers/linkhub.yaml` |
| OpenCode | Terminal | `opencode.json` o `~/.config/opencode/opencode.json` |
| Goose | Agente | `~/.config/goose/config.yaml`, bajo `extensions` |
| LM Studio | Escritorio | `mcp.json` (LM Studio 0.3.17 o superior) |
| Cualquier cliente solo stdio | Herramienta | `npx -y mcp-remote <url> --header x-linkhub-api-key:<clave>` |
| MCP Inspector | Herramienta | `npx @modelcontextprotocol/inspector`, para ver las herramientas y probar llamadas |
| Python (SDK oficial de MCP) | Herramienta | `streamablehttp_client(url, headers=…)`, para scripts y agentes propios |

ChatGPT (conectores/Developer mode) y los conectores web de Claude.ai necesitan una URL pública con OAuth: no funcionan
con API key ni con un dominio interno.

Herramientas que ve el cliente (prefijo `linkhub_`): `list_integrations`, `search`, `get_integration`,
`get_connection`, `connect_app`, `list_actions`, `get_action`, `execute` y `get_execution`.

## API de servicio (LinkHub como backend)

Otra aplicación (por ejemplo una plataforma de marketing) puede usar LinkHub como backend de integraciones con una
API REST en `/api/service/v1`. Queda apagada si no se define `LINKHUB_SERVICE_KEY`.

- **Autenticación**: `Authorization: Bearer <LINKHUB_SERVICE_KEY>`; el tenant va en `X-LinkHub-Tenant`. Cada usuario
  (o cliente) de la app es un tenant de LinkHub: sus credenciales se cifran con su propia clave y nunca salen de
  LinkHub (la API no devuelve tokens).
- **Endpoints**: `POST /tenants`, `GET /integrations[?category=social]`, `GET /integrations/{id}`,
  `GET /connections`, `DELETE /connections/{id}`, `POST /connections/{id}/default`, `POST /connect-links`,
  `POST /execute`, `GET /executions/{id}`.
- **Conectar una cuenta sin el panel de LinkHub**: `POST /connect-links` con `integration_id` y `return_url` devuelve
  una URL firmada (vale 10 minutos). El navegador del usuario va ahí, LinkHub inicia el OAuth del proveedor (o de
  Composio) y vuelve a `return_url?status=connected&integration_id=…&connection_id=…&account_label=…` o
  `?status=error&code=…&message=…`. `return_url` tiene que empezar con un origen de `LINKHUB_SERVICE_RETURN_ORIGINS`.
- **Ejecutar**: `POST /execute` recibe `integration_id`, `action_id`, `input`, `connection_id` e `idempotency_key`.
  `confirm` vale `true` por defecto: la app cliente se encarga de obtener la confirmación del usuario (por ejemplo al
  programar un post). Usá un `idempotency_key` estable por post y red para que un reintento nunca publique dos veces.

## Integraciones

| Sección | App | Proveedor OAuth | Acciones |
|---|---|---|---|
| Google | Gmail | google | `list_messages`, `get_message`, `send_email`, `create_draft`, `trash_message` |
| Google | Google Drive | google | `list_files`, `get_file`, `upload_file`, `create_folder`, `trash_file` |
| Google | Google Calendar | google | `list_calendars`, `list_events`, `create_event`, `delete_event` |
| Google | Google Sheets | google | `get_spreadsheet`, `get_values`, `append_rows`, `update_values`, `create_spreadsheet` |
| Google | Google Docs | google | `get_document`, `create_document`, `append_text` |
| Google | Google Tasks | google | `list_task_lists`, `list_tasks`, `create_task`, `complete_task` |
| Google | Google Slides | google | `get_presentation`, `create_presentation`, `add_slide` |
| Google | Google Meet | google | `create_meeting`, `get_meeting`, `list_past_meetings` |
| Google | Google Forms | google | `get_form`, `list_responses`, `create_form` |
| Google | Google Contactos | google | `search_contacts`, `list_contacts`, `create_contact` |
| Google | Search Console | google | `list_sites`, `query_performance` |
| Google | Google Analytics (GA4) | google | `list_properties`, `run_report` |
| Microsoft | Outlook | microsoft | `list_messages`, `get_message`, `send_mail`, `list_events`, `create_event` |
| Microsoft | OneDrive | microsoft | `list_files`, `get_file`, `upload_file`, `create_folder` |
| Microsoft | Excel | microsoft | `list_worksheets`, `get_range`, `update_range`, `append_rows` |
| Microsoft | To Do | microsoft | `list_task_lists`, `list_tasks`, `create_task`, `complete_task` |
| Microsoft | Teams | microsoft | `list_teams`, `list_channels`, `list_channel_messages`, `send_channel_message`, `list_chats`, `send_chat_message` |
| Microsoft | OneNote | microsoft | `list_notebooks`, `list_sections`, `list_pages`, `get_page`, `create_page` |
| Microsoft | SharePoint | microsoft | `search_sites`, `list_files`, `search_files`, `get_file_text` |
| Social | LinkedIn | linkedin | `get_my_info`, `create_linked_in_post`, `delete_post` |
| Social | Instagram | instagram | `get_user_info`, `get_ig_user_content_publishing_limit`, `post_ig_user_media`, `post_ig_user_media_publish`, `publish_photo` |
| Social | Facebook Pages | meta | `list_pages`, `create_page_post`, `delete_page_post` |
| Social | YouTube | google | `get_my_channel`, `list_my_videos`, `update_video_metadata`, `list_captions`, `get_transcript` (solo videos propios) |
| Social | Threads | threads | `get_profile`, `create_post`, `list_my_posts`, `delete_post` |
| Social | Giphy | giphy (API key) | `search`, `trending`, `random` |
| Social | X (Twitter) | x | `get_me`, `create_post`, `delete_post` |
| Social | Reddit | reddit | `get_me`, `submit_post`, `list_my_posts`, `delete_post` |
| Social | Pinterest | pinterest | `list_boards`, `create_pin`, `delete_pin` |
| Social | Postiz | postiz | `list_integrations`, `create_post` |
| Productividad | Notion | notion | `search`, `get_page`, `create_page`, `append_text`, `query_database` |
| Productividad | Slack | slack | `list_channels`, `read_history`, `send_message`, `search_messages` |
| Productividad | Dropbox | dropbox | `list_folder`, `search`, `get_file`, `upload_file`, `create_shared_link` |
| Productividad | Discord | discord (+ token del bot) | `get_me`, `list_guilds`, `list_channels`, `send_message`, `read_messages` |
| Productividad | Telegram | telegram (token del bot) | `get_bot`, `get_updates`, `send_message`, `send_photo` |
| Productividad | Trello | trello (API key) | `list_boards`, `list_lists`, `list_cards`, `create_card`, `move_card`, `add_comment` |
| Desarrollo | GitHub | github | `get_me`, `list_repos`, `list_issues`, `create_issue` |
| Desarrollo | GitLab | gitlab | `get_me`, `list_projects`, `list_issues`, `create_issue`, `list_merge_requests` |

En el panel también aparecen, como **Pronto**, otras apps del catálogo (Google Maps, Google Ads, TikTok, Bluesky,
Mastodon, Vercel…). Se listan en `app/integrations/_catalog.py`. Para sumar una, seguí
[docs/agregar-integracion.md](docs/agregar-integracion.md).

## Configurar y conectar apps

1. **Configurar el proveedor, una sola vez.** En **Configuración → <proveedor>** el panel muestra la redirect URI
   para registrar, los pasos en el portal del proveedor y el formulario para el Client ID y el Client secret. Se
   guardan cifrados y el secret no se vuelve a mostrar. Una app de Google alcanza para Gmail, Drive, Calendar, Sheets,
   Docs, Tasks, Slides, Meet, Forms, Contactos, Search Console, Analytics y YouTube; una de Microsoft, para Outlook,
   OneDrive, Excel, To Do, Teams, OneNote y SharePoint.
   Telegram y Giphy no tienen inicio de sesión: se configuran solo con el token del bot o la API key y quedan
   listas para usar.
2. **Conectar una cuenta.** En **Conexiones** tocá **+**: LinkHub te manda a la página de inicio de sesión del
   proveedor, autorizás y volvés con la cuenta conectada. LinkHub nunca ve tu contraseña. Si el proveedor todavía no
   está configurado, el **+** te lleva primero a configurarlo y después vuelve a la app.

**Probar la app** (en la misma pantalla de Configuración):
- **Probar credenciales**: sin iniciar sesión, le pregunta al proveedor si acepta el Client ID y el secret (canjea un
  código inválido a propósito) y abre la pantalla de autorización con la redirect URI. Microsoft, LinkedIn,
  Instagram y Slack no permiten validar el secret así: para ellos usá la otra prueba.
- **Probar con inicio de sesión**: hace el flujo completo con permisos mínimos, verifica que se obtiene un token y lo
  descarta. No crea ninguna conexión. Es la prueba definitiva.

En la nube (o si preferís no guardarlas en la base) también se pueden definir como variables de entorno o secretos:
`LINKHUB_<PROVEEDOR>_CLIENT_ID` y `LINKHUB_<PROVEEDOR>_CLIENT_SECRET` (o `_CLIENT_SECRET_FILE`). Si están definidas,
tienen prioridad y el panel las muestra como "Definida en el servidor".

| Proveedor | Portal | A tener en cuenta |
|---|---|---|
| Google | console.cloud.google.com | Habilitá cada API. **Publicá la app** ("En producción"): en modo prueba los permisos vencen a los 7 días. |
| Microsoft | entra.microsoft.com | Cuentas "de cualquier directorio y personales". El secreto de cliente vence según lo que elijas. Teams y SharePoint solo funcionan con cuentas de trabajo o escuela. |
| Meta | developers.facebook.com | Facebook solo permite publicar en **Páginas**, no en perfiles personales. |
| Instagram | developers.facebook.com | La cuenta tiene que ser profesional. Las imágenes tienen que estar en una URL pública HTTPS. |
| LinkedIn | linkedin.com/developers/apps | Productos *Sign In with LinkedIn using OpenID Connect* y *Share on LinkedIn*. |
| X | developer.x.com | OAuth 2.0, tipo Web App, permisos Read and write. El plan Free tiene un cupo mensual bajo. |
| Reddit | reddit.com/prefs/apps | Tipo "web app". |
| Pinterest | developers.pinterest.com | Con "Trial access" solo se publica en el sandbox. |
| GitHub | github.com/settings/developers | OAuth App. |
| Postiz | Postiz → Settings → Developers | Instancia propia: `LINKHUB_POSTIZ_FRONTEND_URL` y `LINKHUB_POSTIZ_API_URL`. |
| Notion | notion.so/profile/integrations | Integración **pública**. Al conectar elegís qué páginas ve LinkHub. |
| Slack | api.slack.com/apps | Token de usuario (`user_scope`): los mensajes salen con tu nombre. Redirect URI HTTPS. |
| Dropbox | dropbox.com/developers/apps | Scoped access; marcá los permisos de archivos y sharing. |
| Threads | developers.facebook.com | Caso de uso "API de Threads"; usá el Threads App ID/Secret. En desarrollo, agregá tu cuenta como Threads Tester. |
| Discord | discord.com/developers/applications | Client ID/Secret **y** el token del bot. Al conectar elegís a qué servidor se suma el bot, que es quien publica. |
| Trello | trello.com/power-ups/admin | Solo la API key (sin secret). Agregá el origen de LinkHub en "Allowed origins". |
| Telegram | @BotFather | Sin inicio de sesión: solo el token del bot. |
| Giphy | developers.giphy.com | Sin inicio de sesión: solo la API key. |
| GitLab | gitlab.com/-/user_settings/applications | Confidential, scopes `api` y `read_user`. Instancia propia: `LINKHUB_GITLAB_URL`. |

La redirect URI (`<LINKHUB_BASE_URL>/oauth/callback/<proveedor>`) solo tiene que ser accesible **desde el navegador**,
no desde internet. Meta exige HTTPS: para eso está Caddy con su CA interna.

## Composio (opcional): conectar sin registrar apps y cientos de apps más

[Composio](https://composio.dev) tiene apps OAuth ya aprobadas por Google, Microsoft, LinkedIn, Slack, Notion y cientos
de servicios más (es lo que usa ClawLink). Con su API key, LinkHub puede usarlo de dos formas:

1. **Modo de conexión por proveedor.** En **Configuración → Google** (o Microsoft, LinkedIn, Slack, Notion, Dropbox,
   GitHub, GitLab, Pinterest) elegís "Composio" en vez de "Mi propia app". Las cuentas se conectan con la app de
   Composio, sin registrar nada, y las acciones de LinkHub se ejecutan a través del proxy de Composio, que agrega la
   autenticación. Forms, Contactos, Threads, X, Facebook, Instagram, Reddit, Discord, Trello, Telegram y Giphy
   siguen necesitando su propia configuración.
2. **Más apps.** La pantalla **Más apps** muestra el catálogo de Composio que LinkHub no tiene nativo (HubSpot,
   Jira, Asana, Salesforce…). Cada una se conecta iniciando sesión (o se usa directo si no requiere login) y sus
   herramientas aparecen como acciones de `cx_<app>`. Hermes las encuentra con `linkhub_search`. Por ahora no se
   incluyen las apps de Composio que piden API key.

**Contras a tener en cuenta:** con Composio los tokens quedan en **sus** servidores (LinkHub guarda solo el id de la
cuenta conectada), rigen sus límites y precios, y las apps gestionadas comparten cuota con otros clientes de Composio.
Las integraciones nativas con tu propia app siguen funcionando igual; podés mezclar ambos modos.

Configuración: **Configuración → Composio** (API key del proyecto) o `LINKHUB_COMPOSIO_API_KEY`. Solo los
administradores pueden cambiar Configuración.

## Datos públicos

Conectores que consultan información pública: **no se conectan ni se configuran**. Hermes los usa directo con
`linkhub_execute`. Son solo de lectura, usan un User-Agent identificable y cachean unos minutos para respetar las
cuotas gratuitas de cada API.

| Conector | Qué hace |
|---|---|
| Wikipedia | Buscar artículos, resumen y texto completo (cualquier idioma) |
| Open-Meteo | Clima actual y pronóstico de hasta 16 días por ciudad o coordenadas |
| OpenStreetMap | Buscar direcciones y lugares; dirección de unas coordenadas |
| Banco Mundial | Datos de países e indicadores: población, PBI, inflación, desempleo… |
| Feriados | Feriados nacionales de más de 100 países |
| Dólar Argentina | Oficial, blue, MEP, CCL, tarjeta, mayorista y cripto (dolarapi.com) |
| Frankfurter | Tipos de cambio del BCE y conversión de monedas |
| CoinGecko | Precios de criptomonedas (solo consulta) |
| Hacker News | Portada, búsqueda y comentarios |
| Bluesky (público) | Perfiles y posts públicos |
| RSS / Atom | Últimas entradas de cualquier feed (bloquea direcciones de la red interna) |
| arXiv | Buscar papers y leer sus resúmenes |
| Open Library | Libros por título, autor o ISBN |
| GitHub (público) | Buscar repos públicos, datos y README |
| npm / PyPI | Versión, dependencias y descargas de paquetes |
| Stack Overflow | Buscar preguntas y leer las respuestas más votadas |

## Instalación en Proxmox

### 1. Crear la VM (en el host Proxmox, como root)

Se necesita Proxmox VE 7.2 o superior, y un storage con el contenido *snippets* habilitado (`local` sirve:
*Datacenter → Storage → local → Edit → Content → Snippets*).

```bash
scp deploy/proxmox/create-vm.sh root@proxmox:/root/
ssh root@proxmox
VMID=210 STORAGE=local-lvm BRIDGE=vmbr0 SSH_KEY_FILE=/root/.ssh/id_rsa.pub ./create-vm.sh
# IP fija:  IP=192.168.0.50/24 GW=192.168.0.1 ./create-vm.sh
```

El script crea una VM Debian 12 con 2 vCPU, 2 GB de RAM y 16 GB de disco. Usa cloud-init para instalar Docker y el
qemu-guest-agent. Para ver la IP: `qm guest cmd 210 network-get-interfaces`.

### 2. Instalar LinkHub (dentro de la VM)

```bash
ssh linkhub@<ip-vm>
git clone https://github.com/arcsurf/linkhub.git /opt/linkhub    # pide usuario y token: el repo es privado
cd /opt/linkhub
./deploy/install.sh linkhub.lan
```

`install.sh` genera `.env` con secretos aleatorios y levanta `linkhub` y `caddy` con Docker Compose. Al final muestra
la contraseña del panel y la API key.

Agregá `<ip-vm> linkhub.lan` a tu DNS local (Pi-hole o el router) o al `/etc/hosts` de tus equipos.
Después instalá la CA de Caddy como confiable:

```bash
docker compose exec caddy cat /data/caddy/pki/authorities/local/root.crt > linkhub-ca.crt
```

### 3. Conectar Hermes

En el panel, **Instalar** muestra el bloque listo para `~/.hermes/config.yaml`:

```yaml
mcp_servers:
  linkhub:
    url: "https://linkhub.lan/mcp"
    headers:
      x-linkhub-api-key: "<LINKHUB_API_KEY>"
```

En la máquina de Hermes también hay que confiar en la CA de Caddy (`linkhub-ca.crt`). Después: `/reload-mcp`.

## Actualizar desde v1

v2 migra la base sola al arrancar y conserva las cuentas conectadas, el historial y la API key. Las redirect URI de
LinkedIn e Instagram no cambian, y Hermes no necesita ningún cambio.

Las apps de LinkedIn e Instagram que cargaste desde el panel en v1 siguen configuradas y se editan desde
**Configuración**. Las conexiones de GitHub hechas con token personal también siguen andando; las nuevas se hacen
por OAuth.

```bash
cd /opt/linkhub
cp -a data data.bak-$(date +%F) && cp .env .env.bak-$(date +%F)    # backup
git pull
git archive HEAD | docker build -t linkhub:latest -    # contexto sin data/ (docker-compose 1.x falla con data/)
docker-compose up -d --no-build                         # o "docker compose" si tenés el plugin v2
docker-compose logs -f linkhub    # "Base de LinkHub v1 detectada: marcándola como revisión 0001"
```

## Usuarios, espacios (multitenant) y cifrado

- **Ingreso con usuario y contraseña.** El primer arranque crea el administrador con `LINKHUB_ADMIN_USERNAME` /
  `LINKHUB_ADMIN_PASSWORD` / `LINKHUB_ADMIN_EMAIL` (al actualizar desde la versión de contraseña única: usuario
  `admin` con la misma contraseña de siempre). Las contraseñas se guardan con scrypt; nunca en claro.
- **Un espacio (tenant) por cliente.** Desde **Usuarios** el administrador crea clientes (cada uno con su espacio) o
  suma usuarios a un espacio existente. Cada espacio tiene sus propias conexiones, apps OAuth, API keys y registros, y
  un usuario solo ve el suyo. Deshabilitar un espacio corta sus sesiones y sus API keys al instante.
- **Credenciales cifradas por espacio** (envelope encryption): cada espacio tiene una clave de datos propia (Fernet) que
  cifra todos sus tokens y secrets; esa clave se guarda cifrada con la clave maestra (`LINKHUB_SECRET_KEY`). Con la
  clave de un cliente no se pueden leer los secretos de otro. Al actualizar, lo ya guardado se re-cifra solo.
- **Recuperación de contraseña por email**: "¿Olvidaste la contraseña?" manda un link de un solo uso que vence en 30
  minutos (configurá `LINKHUB_SMTP_*`). La respuesta es la misma exista o no la cuenta, hay límite de pedidos y, al
  cambiar la contraseña, se cierran las sesiones abiertas y llega un aviso por correo. Sin SMTP, el admin puede mandar
  la contraseña a mano desde Usuarios.
- **Protecciones**: bloqueo tras 5 intentos fallidos (por IP y por usuario), CSRF en todos los formularios, cookie de
  sesión firmada `HttpOnly`/`SameSite=Lax` (y `Secure` con HTTPS), sesión nueva en cada ingreso.
- Registro abierto opcional (`LINKHUB_ALLOW_SIGNUP=true`): cualquiera crea su propio espacio en `/signup`.

## Arquitectura

```
app/
  sdk/            API estable para escribir integraciones (Action, Integration, Provider, helpers HTTP/schema)
  core/           config, cifrado, tenancy, registro automático, servicios (catálogo, OAuth, conexiones, ejecución)
    db/           SQLAlchemy Core + migraciones Alembic (SQLite o PostgreSQL)
  providers/<id>/ una app OAuth por proveedor (google, microsoft, meta, instagram, linkedin, reddit, pinterest, x)
  integrations/<id>/  una carpeta por app: integration.py (metadatos y acciones), actions.py, icon.svg
  mcp/            servidor MCP (stateless)
  web/            panel: rutas, plantillas, estáticos (sin CDNs) y traducciones (locales/)
```

- **Modular**: cada integración es una carpeta. El registro la descubre sola y la valida al arrancar: id,
  proveedor, JSON Schema de cada acción. Con `LINKHUB_INTEGRATIONS` se activan solo algunas.
- **Sin estado**: sesiones en cookie firmada; estados OAuth, throttle de login y API keys en la base; MCP en modo
  `stateless_http`. Cualquier réplica atiende cualquier pedido.
- **Multi-tenant**: todas las tablas tienen `tenant_id` y todas las queries filtran por él.

Más detalle en [docs/agregar-integracion.md](docs/agregar-integracion.md).

## Llevarlo a la nube

1. **Base de datos**: `DATABASE_URL=postgresql+psycopg://…` (RDS, Cloud SQL, Neon, Supabase…).
2. **Migraciones**: `LINKHUB_AUTO_MIGRATE=false` en las réplicas, y antes de cada deploy:
   `python -m app.core.db.migrate`.
3. **Réplicas**: tantas como quieras detrás de un balanceador. Health checks: `/healthz` (vida) y `/readyz` (base).
4. **Secretos**: `LINKHUB_SECRET_KEY(S)`, `LINKHUB_API_KEY`, `LINKHUB_ADMIN_PASSWORD` (solo el primer arranque), `LINKHUB_SMTP_PASSWORD` y las apps OAuth
   (`LINKHUB_<PROVEEDOR>_CLIENT_ID` / `_CLIENT_SECRET`, o `_CLIENT_SECRET_FILE`) desde el gestor de secretos de la
   nube, o desde el panel. Las apps OAuth son de la plataforma: todos los tenants las comparten y cada usuario solo
   inicia sesión.
   Rotación de la clave de cifrado: `LINKHUB_SECRET_KEYS=<nueva>,<vieja>`.
5. **Logs**: `LINKHUB_LOG_FORMAT=json`. Incluyen tenant, integración y execution_id, nunca tokens.
6. **URL pública**: `LINKHUB_BASE_URL=https://tu-dominio`. Actualizá las redirect URI en cada proveedor.

Pendiente para un SaaS completo: rate limiting por tenant, y un lock distribuido para renovar tokens que rotan (X)
desde varias réplicas a la vez.

## Desarrollo

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest anyio
.venv/bin/python -m pytest -q
# mismos tests contra PostgreSQL:
docker run -d --rm --name lh-pg -e POSTGRES_PASSWORD=test -e POSTGRES_DB=linkhub -p 55432:5432 postgres:16-alpine
LINKHUB_TEST_DATABASE_URL=postgresql+psycopg://postgres:test@127.0.0.1:55432/linkhub .venv/bin/python -m pytest -q
```

Panel local, sin Docker:

```bash
LINKHUB_SECRET_KEY=$(.venv/bin/python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())") \
LINKHUB_API_KEY=dev LINKHUB_ADMIN_PASSWORD=dev LINKHUB_BASE_URL=http://localhost:8080 LINKHUB_LANGUAGE=es \
.venv/bin/uvicorn app.main:create_app --factory --port 8080
```

## Operación

- Logs: `docker compose logs -f linkhub`.
- Backup: la carpeta `data/` (o tu PostgreSQL) **más** `.env`. Sin `LINKHUB_SECRET_KEY` las credenciales no se pueden
  descifrar.
- Actualizar: `git pull && git archive HEAD | docker build -t linkhub:latest - && docker compose up -d --no-build`
  (con docker-compose 1.x, `docker-compose`).
- Las versiones de las APIs se configuran en `.env` (ver `.env.example`).
- Traducciones: `python scripts/i18n_keys.py --check` después de cambiar textos del panel.
