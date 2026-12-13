# LinkHub

**English** · [Español](README.es.md)

A **self-hosted** integration hub. It exposes an **MCP server** (streamable HTTP) that Hermes, Claude Code or any MCP
client uses to work with Gmail, Drive, Calendar, Outlook, LinkedIn, Instagram, X and many more apps. Credentials stay
**on your infrastructure**, encrypted, and never go through a third party.

Today it runs on a Proxmox VM with SQLite. It is designed to move to the cloud without a rewrite: PostgreSQL,
multiple stateless replicas and multi-tenancy built into the data model.

![LinkHub connections panel](docs/img/conexiones.png)

## What's included

- **MCP server** at `/mcp`, protected by an API key. Tools prefixed with `linkhub_`: `list_integrations`,
  `search`, `get_integration`, `get_connection`, `connect_app`, `list_actions`, `get_action`, `execute` and
  `get_execution`.
- **Web panel**:
  - **Connections**: catalog by section (Google, Microsoft, Social media…), with search (Ctrl+K) and the status of
    each app.
  - **Install**: copy-ready recipes for 18 MCP clients (see [MCP clients](#mcp-clients)) and API key management.
  - **Logs**: execution history with filters.
  - **Public data**: connectors that need no account (weather, Wikipedia, exchange rates, papers…).
  - **Settings**: each provider's OAuth apps (client ID and secret, encrypted).
- **Security**:
  - Credentials are encrypted with Fernet and keys can be rotated.
  - API keys are stored hashed.
  - Writes and deletes require `confirm=true`, and `idempotency_key` prevents duplicate posts.
  - OAuth `state` values are single-use and PKCE is used where the provider supports it.
  - CSRF, strict CSP and login lockout after 5 failed attempts.
- **Automatic token renewal** (refresh tokens for Google, Microsoft, X, Reddit, Pinterest; long-lived Instagram
  token).
- **Panel in 7 languages** (see [Languages](#languages)).

## Languages

The panel is available in these languages. English is the primary language and the one used when no other is chosen.

| Code | Language |
|---|---|
| `en` | English (primary) |
| `es` | Español (Spanish) |
| `de` | Deutsch (German) |
| `fr` | Français (French) |
| `sv` | Svenska (Swedish) |
| `zh` | 中文 (Simplified Chinese) |
| `ja` | 日本語 (Japanese) |

- **Each user picks their language** with the selector in the sidebar, from **My account → Language**, or on the
  sign-in screen. It is stored in a browser cookie, so it also applies before signing in.
- **Installation default**: `LINKHUB_LANGUAGE=es` (or `de`, `fr`, `sv`, `zh`, `ja`) in `.env`. Without that
  variable the panel starts in English.
- **What is translated**: the whole panel interface (menus, screens, buttons, notices and form errors, and the MCP
  client recipes). Integration and action names and descriptions, the steps to create each OAuth app and some
  technical messages from providers are still shown in their original language.
- **How it works**: strings are written in English in templates (`_("…")`) and in Python (`N_("…")`); that text is
  the key in `app/web/locales/<language>.json`. A missing translation falls back to English.
  `python scripts/i18n_keys.py --check` lists missing or extra keys per language and flags a translation that lost a
  `{parameter}` or an HTML tag. The test suite runs the same check.

## MCP clients

LinkHub exposes an MCP server (streamable HTTP) at `<LINKHUB_BASE_URL>/mcp`. Each client authenticates with an API key
in the `x-linkhub-api-key` header (`Authorization: Bearer` is also accepted). The panel's **Install** screen has a
copy-ready configuration for each one, with the URL and API key already filled in:

| Client | Type | Where the configuration goes |
|---|---|---|
| Hermes Agent | Agent | `~/.hermes/config.yaml`, under `mcp_servers` |
| Claude Code | Terminal | `claude mcp add --transport http --scope user linkhub …` |
| Claude Desktop | Desktop | `claude_desktop_config.json`, through the `mcp-remote` bridge (Node.js 18+) |
| Cursor | Editor/IDE | `~/.cursor/mcp.json` (global) or `.cursor/mcp.json` (project) |
| VS Code (GitHub Copilot) | Editor/IDE | `.vscode/mcp.json` or `code --add-mcp …` |
| Windsurf | Editor/IDE | `~/.codeium/windsurf/mcp_config.json` (uses `serverUrl`) |
| OpenAI Codex (CLI and IDE) | Terminal | `~/.codex/config.toml` |
| Gemini CLI | Terminal | `~/.gemini/settings.json` (uses `httpUrl`) or `gemini mcp add …` |
| Zed | Editor/IDE | `~/.config/zed/settings.json`, inside `context_servers` |
| Cline | Editor/IDE | `cline_mcp_settings.json` (`type: streamableHttp`) |
| Roo Code | Editor/IDE | `.roo/mcp.json` or the global MCP settings |
| Continue | Editor/IDE | `.continue/mcpServers/linkhub.yaml` |
| OpenCode | Terminal | `opencode.json` or `~/.config/opencode/opencode.json` |
| Goose | Agent | `~/.config/goose/config.yaml`, under `extensions` |
| LM Studio | Desktop | `mcp.json` (LM Studio 0.3.17 or later) |
| Any stdio-only client | Tool | `npx -y mcp-remote <url> --header x-linkhub-api-key:<key>` |
| MCP Inspector | Tool | `npx @modelcontextprotocol/inspector`, to browse the tools and test calls |
| Python (official MCP SDK) | Tool | `streamablehttp_client(url, headers=…)`, for your own scripts and agents |

ChatGPT (connectors/Developer mode) and Claude.ai web connectors need a public URL with OAuth: they do not work with an
API key or with an internal domain.

## Service API (LinkHub as a backend)

Another application (for example a marketing platform) can use LinkHub as its integrations backend through a
REST API under `/api/service/v1`. It is off unless `LINKHUB_SERVICE_KEY` is set.

- **Auth**: `Authorization: Bearer <LINKHUB_SERVICE_KEY>`; the tenant goes in `X-LinkHub-Tenant`. Each end user
  (or customer) of the client app is a LinkHub tenant, so their credentials are encrypted with their own key and
  never leave LinkHub: the API never returns tokens.
- **Endpoints**: `POST /tenants`, `GET /integrations[?category=social]`, `GET /integrations/{id}`,
  `GET /connections`, `DELETE /connections/{id}`, `POST /connections/{id}/default`, `POST /connect-links`,
  `POST /execute`, `GET /executions/{id}`.
- **Connecting an account without the LinkHub panel**: `POST /connect-links` with `integration_id` and
  `return_url` returns a signed URL (valid 10 minutes). Send the user's browser there; LinkHub starts the provider's
  OAuth (or Composio's) and then redirects to `return_url?status=connected&integration_id=…&connection_id=…&account_label=…`
  or `?status=error&code=…&message=…`. `return_url` must start with one of `LINKHUB_SERVICE_RETURN_ORIGINS`.
- **Execute**: `POST /execute` takes `integration_id`, `action_id`, `input`, `connection_id` and `idempotency_key`.
  `confirm` defaults to `true`: the client app is responsible for getting the user's confirmation (for example
  when they schedule a post). Use a stable `idempotency_key` per post and network so retries never publish twice.

## Integrations

| Section | App | OAuth provider | Actions |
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
| Google | Google Contacts | google | `search_contacts`, `list_contacts`, `create_contact` |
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
| Social | YouTube | google | `get_my_channel`, `list_my_videos`, `update_video_metadata`, `list_captions`, `get_transcript` (own videos only) |
| Social | Threads | threads | `get_profile`, `create_post`, `list_my_posts`, `delete_post` |
| Social | Giphy | giphy (API key) | `search`, `trending`, `random` |
| Social | X (Twitter) | x | `get_me`, `create_post`, `delete_post` |
| Social | Reddit | reddit | `get_me`, `submit_post`, `list_my_posts`, `delete_post` |
| Social | Pinterest | pinterest | `list_boards`, `create_pin`, `delete_pin` |
| Social | Postiz | postiz | `list_integrations`, `create_post` |
| Productivity | Notion | notion | `search`, `get_page`, `create_page`, `append_text`, `query_database` |
| Productivity | Slack | slack | `list_channels`, `read_history`, `send_message`, `search_messages` |
| Productivity | Dropbox | dropbox | `list_folder`, `search`, `get_file`, `upload_file`, `create_shared_link` |
| Productivity | Discord | discord (+ bot token) | `get_me`, `list_guilds`, `list_channels`, `send_message`, `read_messages` |
| Productivity | Telegram | telegram (bot token) | `get_bot`, `get_updates`, `send_message`, `send_photo` |
| Productivity | Trello | trello (API key) | `list_boards`, `list_lists`, `list_cards`, `create_card`, `move_card`, `add_comment` |
| Development | GitHub | github | `get_me`, `list_repos`, `list_issues`, `create_issue` |
| Development | GitLab | gitlab | `get_me`, `list_projects`, `list_issues`, `create_issue`, `list_merge_requests` |

The panel also shows other catalog apps as **Soon** (Google Maps, Google Ads, TikTok, Bluesky, Mastodon, Vercel…).
They are listed in `app/integrations/_catalog.py`. To add one, follow
[docs/agregar-integracion.md](docs/agregar-integracion.md) (in Spanish).

## Setting up and connecting apps

1. **Set up the provider, once.** Under **Settings → <provider>** the panel shows the redirect URI to register, the
   steps in the provider's portal and the form for the Client ID and Client secret. They are stored encrypted and the
   secret is never shown again. One Google app covers Gmail, Drive, Calendar, Sheets, Docs, Tasks, Slides, Meet,
   Forms, Contacts, Search Console, Analytics and YouTube; one Microsoft app covers Outlook, OneDrive, Excel, To Do,
   Teams, OneNote and SharePoint.
   Telegram and Giphy have no sign-in: they are configured with just the bot token or the API key and are ready to
   use.
2. **Connect an account.** In **Connections** press **+**: LinkHub sends you to the provider's sign-in page, you
   authorize and come back with the account connected. LinkHub never sees your password. If the provider is not set
   up yet, **+** first takes you to set it up and then returns to the app.

**Testing the app** (on the same Settings screen):
- **Test credentials**: without signing in, asks the provider whether it accepts the Client ID and secret (it
  deliberately exchanges an invalid code) and opens the authorization screen with the redirect URI. Microsoft,
  LinkedIn, Instagram and Slack do not allow validating the secret this way: use the other test for them.
- **Test with sign-in**: runs the full flow with minimal permissions, checks that a token is obtained and discards it.
  It does not create any connection. This is the definitive test.

In the cloud (or if you prefer not to store them in the database) they can also be defined as environment variables or
secrets: `LINKHUB_<PROVIDER>_CLIENT_ID` and `LINKHUB_<PROVIDER>_CLIENT_SECRET` (or `_CLIENT_SECRET_FILE`). If they are
set, they take precedence and the panel shows them as "Defined on the server".

| Provider | Portal | Keep in mind |
|---|---|---|
| Google | console.cloud.google.com | Enable each API. **Publish the app** ("In production"): in testing mode permissions expire after 7 days. |
| Microsoft | entra.microsoft.com | Accounts "in any directory and personal". The client secret expires according to what you choose. Teams and SharePoint only work with work or school accounts. |
| Meta | developers.facebook.com | Facebook only allows posting to **Pages**, not personal profiles. |
| Instagram | developers.facebook.com | The account must be professional. Images must be at a public HTTPS URL. |
| LinkedIn | linkedin.com/developers/apps | Products *Sign In with LinkedIn using OpenID Connect* and *Share on LinkedIn*. |
| X | developer.x.com | OAuth 2.0, Web App type, Read and write permissions. The Free plan has a low monthly quota. |
| Reddit | reddit.com/prefs/apps | "web app" type. |
| Pinterest | developers.pinterest.com | With "Trial access" you can only post to the sandbox. |
| GitHub | github.com/settings/developers | OAuth App. |
| Postiz | Postiz → Settings → Developers | Self-hosted instance: `LINKHUB_POSTIZ_FRONTEND_URL` and `LINKHUB_POSTIZ_API_URL`. |
| Notion | notion.so/profile/integrations | **Public** integration. When connecting you choose which pages LinkHub can see. |
| Slack | api.slack.com/apps | User token (`user_scope`): messages are sent under your name. HTTPS redirect URI. |
| Dropbox | dropbox.com/developers/apps | Scoped access; tick the files and sharing permissions. |
| Threads | developers.facebook.com | "Threads API" use case; use the Threads App ID/Secret. In development, add your account as a Threads Tester. |
| Discord | discord.com/developers/applications | Client ID/Secret **and** the bot token. When connecting you choose which server the bot joins; the bot is the one that posts. |
| Trello | trello.com/power-ups/admin | API key only (no secret). Add the LinkHub origin under "Allowed origins". |
| Telegram | @BotFather | No sign-in: just the bot token. |
| Giphy | developers.giphy.com | No sign-in: just the API key. |
| GitLab | gitlab.com/-/user_settings/applications | Confidential, scopes `api` and `read_user`. Self-hosted instance: `LINKHUB_GITLAB_URL`. |

The redirect URI (`<LINKHUB_BASE_URL>/oauth/callback/<provider>`) only has to be reachable **from the browser**, not
from the internet. Meta requires HTTPS: that is what Caddy with its internal CA is for.

## Composio (optional): connect without registering apps, plus hundreds more apps

[Composio](https://composio.dev) has OAuth apps already approved by Google, Microsoft, LinkedIn, Slack, Notion and
hundreds of other services. With its API key, LinkHub can use it in two ways:

1. **Connection mode per provider.** In **Settings → Google** (or Microsoft, LinkedIn, Slack, Notion, Dropbox,
   GitHub, GitLab, Pinterest) choose "Composio" instead of "My own app". Accounts are connected with Composio's app,
   with nothing to register, and LinkHub's actions run through Composio's proxy, which adds the authentication.
   Forms, Contacts, Threads, X, Facebook, Instagram, Reddit, Discord, Trello, Telegram and Giphy still need their own
   setup.
2. **More apps.** The **More apps** screen shows the Composio catalog that LinkHub does not have natively (HubSpot,
   Jira, Asana, Salesforce…). Each one is connected by signing in (or used directly if it needs no login) and its
   tools appear as actions of `cx_<app>`. Hermes finds them with `linkhub_search`. Composio apps that require an API
   key are not included yet.

**Trade-offs:** with Composio the tokens live on **their** servers (LinkHub only stores the connected account id),
their limits and pricing apply, and managed apps share quota with other Composio customers. Native integrations with
your own app keep working the same; you can mix both modes.

Setup: **Settings → Composio** (project API key) or `LINKHUB_COMPOSIO_API_KEY`. Only administrators can change
Settings.

## Public data

Connectors that query public information: **nothing to connect or configure**. Hermes uses them directly with
`linkhub_execute`. They are read-only, use an identifiable User-Agent and cache for a few minutes to respect each API's
free quotas.

| Connector | What it does |
|---|---|
| Wikipedia | Search articles, summary and full text (any language) |
| Open-Meteo | Current weather and up to 16-day forecast by city or coordinates |
| OpenStreetMap | Search addresses and places; address for given coordinates |
| World Bank | Country data and indicators: population, GDP, inflation, unemployment… |
| Public holidays | National holidays for more than 100 countries |
| Argentine dollar | Official, blue, MEP, CCL, card, wholesale and crypto rates (dolarapi.com) |
| Frankfurter | ECB exchange rates and currency conversion |
| CoinGecko | Cryptocurrency prices (read-only) |
| Hacker News | Front page, search and comments |
| Bluesky (public) | Public profiles and posts |
| RSS / Atom | Latest entries from any feed (blocks internal network addresses) |
| arXiv | Search papers and read their abstracts |
| Open Library | Books by title, author or ISBN |
| GitHub (public) | Search public repos, details and README |
| npm / PyPI | Package version, dependencies and downloads |
| Stack Overflow | Search questions and read the top-voted answers |

## Installing on Proxmox

### 1. Create the VM (on the Proxmox host, as root)

You need Proxmox VE 7.2 or later, and a storage with the *snippets* content type enabled (`local` works:
*Datacenter → Storage → local → Edit → Content → Snippets*).

```bash
scp deploy/proxmox/create-vm.sh root@proxmox:/root/
ssh root@proxmox
VMID=210 STORAGE=local-lvm BRIDGE=vmbr0 SSH_KEY_FILE=/root/.ssh/id_rsa.pub ./create-vm.sh
# Static IP:  IP=192.168.0.50/24 GW=192.168.0.1 ./create-vm.sh
```

The script creates a Debian 12 VM with 2 vCPUs, 2 GB of RAM and a 16 GB disk. It uses cloud-init to install Docker and
the qemu-guest-agent. To see the IP: `qm guest cmd 210 network-get-interfaces`.

### 2. Install LinkHub (inside the VM)

```bash
ssh linkhub@<vm-ip>
git clone https://github.com/arcsurf/linkhub.git /opt/linkhub    # asks for user and token: the repo is private
cd /opt/linkhub
./deploy/install.sh linkhub.lan
```

`install.sh` generates `.env` with random secrets and starts `linkhub` and `caddy` with Docker Compose. At the end it
shows the panel password and the API key.

Add `<vm-ip> linkhub.lan` to your local DNS (Pi-hole or the router) or to your machines' `/etc/hosts`.
Then install Caddy's CA as trusted:

```bash
docker compose exec caddy cat /data/caddy/pki/authorities/local/root.crt > linkhub-ca.crt
```

### 3. Connect Hermes

In the panel, **Install** shows the block ready for `~/.hermes/config.yaml`:

```yaml
mcp_servers:
  linkhub:
    url: "https://linkhub.lan/mcp"
    headers:
      x-linkhub-api-key: "<LINKHUB_API_KEY>"
```

The Hermes machine also has to trust Caddy's CA (`linkhub-ca.crt`). Then: `/reload-mcp`. For other clients, see
[MCP clients](#mcp-clients).

## Upgrading from v1

v2 migrates the database by itself on startup and keeps connected accounts, history and the API key. The LinkedIn and
Instagram redirect URIs do not change, and Hermes needs no changes.

LinkedIn and Instagram apps you set up from the panel in v1 stay configured and are edited from **Settings**. GitHub
connections made with a personal token keep working too; new ones use OAuth.

```bash
cd /opt/linkhub
cp -a data data.bak-$(date +%F) && cp .env .env.bak-$(date +%F)    # backup
git pull
git archive HEAD | docker build -t linkhub:latest -    # context without data/ (docker-compose 1.x fails with data/)
docker-compose up -d --no-build                         # or "docker compose" if you have the v2 plugin
docker-compose logs -f linkhub    # "Base de LinkHub v1 detectada: marcándola como revisión 0001"
```

## Users, spaces (multi-tenant) and encryption

- **Sign-in with username and password.** The first startup creates the administrator with `LINKHUB_ADMIN_USERNAME` /
  `LINKHUB_ADMIN_PASSWORD` / `LINKHUB_ADMIN_EMAIL` (when upgrading from the single-password version: user `admin`
  with the same password as before). Passwords are stored with scrypt, never in plain text.
- **One space (tenant) per customer.** From **Users** the administrator creates customers (each with its own space)
  or adds users to an existing space. Each space has its own connections, OAuth apps, API keys and logs, and a user
  only sees their own. Disabling a space cuts its sessions and API keys immediately.
- **Credentials encrypted per space** (envelope encryption): each space has its own data key (Fernet) that encrypts
  all its tokens and secrets; that key is stored encrypted with the master key (`LINKHUB_SECRET_KEY`). One customer's
  key cannot read another's secrets. On upgrade, existing data is re-encrypted automatically.
- **Password recovery by email**: "Forgot your password?" sends a single-use link that expires in 30 minutes
  (configure `LINKHUB_SMTP_*`). The response is the same whether or not the account exists, requests are rate-limited
  and, when the password changes, open sessions are signed out and a notice is emailed. Without SMTP, the admin can
  set the password manually from Users.
- **Protections**: lockout after 5 failed attempts (per IP and per user), CSRF on every form, signed session cookie
  `HttpOnly`/`SameSite=Lax` (and `Secure` over HTTPS), new session on every sign-in.
- Optional open sign-up (`LINKHUB_ALLOW_SIGNUP=true`): anyone can create their own space at `/signup`.

## Architecture

```
app/
  sdk/            stable API for writing integrations (Action, Integration, Provider, HTTP/schema helpers)
  core/           config, encryption, tenancy, auto-registration, services (catalog, OAuth, connections, execution)
    db/           SQLAlchemy Core + Alembic migrations (SQLite or PostgreSQL)
  providers/<id>/ one OAuth app per provider (google, microsoft, meta, instagram, linkedin, reddit, pinterest, x…)
  integrations/<id>/  one folder per app: integration.py (metadata and actions), actions.py, icon.svg
  mcp/            MCP server (stateless)
  web/            panel: routes, templates, static files (no CDNs) and translations (locales/)
```

- **Modular**: each integration is a folder. The registry discovers it and validates it on startup: id, provider,
  JSON Schema of each action. `LINKHUB_INTEGRATIONS` enables only some of them.
- **Stateless**: sessions in a signed cookie; OAuth states, login throttling and API keys in the database; MCP in
  `stateless_http` mode. Any replica serves any request.
- **Multi-tenant**: every table has a `tenant_id` and every query filters by it.

More detail in [docs/agregar-integracion.md](docs/agregar-integracion.md) (in Spanish).

## Moving to the cloud

1. **Database**: `DATABASE_URL=postgresql+psycopg://…` (RDS, Cloud SQL, Neon, Supabase…).
2. **Migrations**: `LINKHUB_AUTO_MIGRATE=false` on the replicas, and before each deploy:
   `python -m app.core.db.migrate`.
3. **Replicas**: as many as you want behind a load balancer. Health checks: `/healthz` (liveness) and `/readyz`
   (database).
4. **Secrets**: `LINKHUB_SECRET_KEY(S)`, `LINKHUB_API_KEY`, `LINKHUB_ADMIN_PASSWORD` (first startup only),
   `LINKHUB_SMTP_PASSWORD` and the OAuth apps (`LINKHUB_<PROVIDER>_CLIENT_ID` / `_CLIENT_SECRET`, or
   `_CLIENT_SECRET_FILE`) from the cloud's secret manager, or from the panel. OAuth apps belong to the platform: all
   tenants share them and each user only signs in.
   Encryption key rotation: `LINKHUB_SECRET_KEYS=<new>,<old>`.
5. **Logs**: `LINKHUB_LOG_FORMAT=json`. They include tenant, integration and execution_id, never tokens.
6. **Public URL**: `LINKHUB_BASE_URL=https://your-domain`. Update the redirect URIs at each provider.

Still pending for a full SaaS: per-tenant rate limiting, and a distributed lock to renew rotating tokens (X) from
several replicas at once.

## Development

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest anyio
.venv/bin/python -m pytest -q
# same tests against PostgreSQL:
docker run -d --rm --name lh-pg -e POSTGRES_PASSWORD=test -e POSTGRES_DB=linkhub -p 55432:5432 postgres:16-alpine
LINKHUB_TEST_DATABASE_URL=postgresql+psycopg://postgres:test@127.0.0.1:55432/linkhub .venv/bin/python -m pytest -q
```

Local panel, without Docker:

```bash
LINKHUB_SECRET_KEY=$(.venv/bin/python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())") \
LINKHUB_API_KEY=dev LINKHUB_ADMIN_PASSWORD=dev LINKHUB_BASE_URL=http://localhost:8080 \
.venv/bin/uvicorn app.main:create_app --factory --port 8080
```

## Operations

- Logs: `docker compose logs -f linkhub`.
- Backup: the `data/` folder (or your PostgreSQL) **plus** `.env`. Without `LINKHUB_SECRET_KEY` the credentials cannot
  be decrypted.
- Upgrade: `git pull && git archive HEAD | docker build -t linkhub:latest - && docker compose up -d --no-build`
  (with docker-compose 1.x, `docker-compose`).
- API versions are configured in `.env` (see `.env.example`).
- Translations: run `python scripts/i18n_keys.py --check` after changing panel strings.
