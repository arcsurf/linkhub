# LinkHub

Hub de integraciones **auto-hospedado**: corriendo en una VM tuya en Proxmox. Expone un **servidor MCP** (streamable HTTP) que Hermes, Claude Code o
cualquier cliente MCP usan para publicar en LinkedIn, Instagram y GitHub. Las credenciales quedan **en tu red**,
cifradas en disco, y nunca pasan por un tercero.

## Qué incluye

- **Servidor MCP** en `/mcp`, protegido con API key. Tiene las mismas herramientas que ClawLink, con prefijo `linkhub_`:
  `list_integrations`, `search`, `get_integration`, `get_connection`, `connect_app`, `list_actions`, `get_action`,
  `execute` y `get_execution`.
- **Panel web** con contraseña. Desde ahí cargás las credenciales de tus apps, conectás cuentas por OAuth,
  desconectás y ves el historial de ejecuciones.
- **Seguridad**:
  - Las credenciales se cifran con Fernet (AES + HMAC).
  - Las escrituras y los borrados exigen `confirm=true`.
  - `idempotency_key` evita publicar dos veces.
  - Los `state` de OAuth son de un solo uso y vencen a los 10 minutos.
  - Los formularios tienen protección CSRF y el login se bloquea tras 5 intentos fallidos.
- **Renovación automática** del token de Instagram, que dura 60 días y se renueva cuando faltan 7.
- **HTTPS** con Caddy, usando su CA interna en la LAN o Let's Encrypt si tenés dominio público.

### Integraciones

| App | Autenticación | Acciones |
|---|---|---|
| LinkedIn | OAuth 2.0 (tu app) | `get_my_info`, `create_linked_in_post` (texto, hashtags reales, imágenes), `delete_post` |
| Instagram | OAuth (Instagram Login, tu app de Meta) | `get_user_info`, `get_ig_user_content_publishing_limit`, `post_ig_user_media`, `post_ig_user_media_publish`, `publish_photo` |
| GitHub | Token personal | `get_me`, `list_repos`, `list_issues`, `create_issue` |

Para sumar otra app, creá un módulo en `app/integrations/` con un objeto `INTEGRATION` y registralo en
`app/integrations/__init__.py`. Usá `github.py` como modelo si la app se conecta con API key, o `linkedin.py` si usa OAuth.

## Diferencia clave con ClawLink

ClawLink usa **sus** apps de LinkedIn y Meta, ya aprobadas. Auto-hospedado, cada app la registrás **vos**,
una sola vez y sin costo:

- **LinkedIn**: en <https://www.linkedin.com/developers/apps> creá una app. Agregale los productos
  *Sign In with LinkedIn using OpenID Connect* y *Share on LinkedIn*. Copiá el Client ID y el Client Secret.
  En *Auth → Authorized redirect URLs* pegá la URL de callback que muestra el panel.
- **Instagram**: la cuenta tiene que ser **profesional** (Empresa o Creador). En <https://developers.facebook.com/apps>
  creá una app de tipo *Business* y agregale el producto *Instagram → API setup with Instagram login*.
  Usá el *Instagram App ID* y el *App Secret*, y cargá la URL de callback en *Business login settings*.
  Mientras la app esté en modo desarrollo, agregá tu cuenta como *Instagram tester* y aceptá la invitación.
- **GitHub**: creá un token en <https://github.com/settings/tokens>.

La URL de callback solo tiene que ser accesible **desde tu navegador**, no desde internet. Meta exige que sea HTTPS:
para eso está Caddy con su CA interna.

Hay un límite real: Instagram **descarga la imagen desde una URL pública HTTPS**. Las imágenes tienen que estar en
internet (por ejemplo, un link público de GitHub, Cloudinary o S3); no pueden estar en la VM.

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

### 3. Configurar

1. Abrí `https://linkhub.lan` e ingresá con la contraseña del panel.
2. En cada integración, cargá el Client ID y el Secret, y tocá **Conectar cuenta**.
3. Agregá LinkHub a Hermes con `hermes config set` o editando `mcp_servers` (el panel muestra el bloque listo):

```yaml
mcp_servers:
  linkhub:
    url: "https://linkhub.lan/mcp"
    headers:
      x-linkhub-api-key: "<LINKHUB_API_KEY>"
```

En la máquina de Hermes también hay que confiar en la CA de Caddy (`linkhub-ca.crt`). Si no, publicá el puerto
8080 en `docker-compose.yml` y usá `http://<ip-vm>:8080/mcp` dentro de la LAN.

## Desarrollo

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest anyio
.venv/bin/python -m pytest -q
```

Hay dos tipos de tests:

- **Unitarios**: prueban OAuth, publicaciones, idempotencia, renovación de tokens, cifrado y validaciones contra
  APIs simuladas.
- **De punta a punta**: levantan uvicorn y le hablan por MCP real (streamable HTTP) y por el panel.

## Operación

- Logs: `docker compose logs -f linkhub`.
- Backup: la carpeta `data/` (SQLite) **más** `.env`. Sin `LINKHUB_SECRET_KEY` las credenciales no se pueden descifrar.
- Actualizar: `git pull && git archive HEAD | docker build -t linkhub:latest - && docker compose up -d --no-build` (con docker-compose 1.x, `docker-compose`).
- Las versiones de las APIs se configuran con `LINKHUB_LINKEDIN_VERSION` (formato AAAAMM, caduca a los ~12 meses)
  y `LINKHUB_IG_GRAPH_VERSION` en `.env`.
