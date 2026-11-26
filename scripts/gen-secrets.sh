#!/usr/bin/env bash
# Crea .env a partir de .env.example con secretos aleatorios (no pisa un .env existente).
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ -f .env ]]; then
  echo ".env ya existe; no lo toco." >&2
  exit 0
fi

rand() { head -c "$1" /dev/urandom | base64 | tr -d '\n=' | tr '+/' '-_'; }
FERNET=$(head -c 32 /dev/urandom | base64 | tr '+/' '-_' | tr -d '\n')
API_KEY="lh_$(rand 32)"
ADMIN="$(rand 18)"
HOST="${1:-linkhub.lan}"

sed -e "s|^LINKHUB_SECRET_KEY=.*|LINKHUB_SECRET_KEY=${FERNET}|" \
    -e "s|^LINKHUB_API_KEY=.*|LINKHUB_API_KEY=${API_KEY}|" \
    -e "s|^LINKHUB_ADMIN_PASSWORD=.*|LINKHUB_ADMIN_PASSWORD=${ADMIN}|" \
    -e "s|^LINKHUB_BASE_URL=.*|LINKHUB_BASE_URL=https://${HOST}|" \
    -e "s|^LINKHUB_HOSTNAME=.*|LINKHUB_HOSTNAME=${HOST}|" \
    .env.example > .env
chmod 600 .env
echo "Creado .env para https://${HOST}"
echo "  Panel: usuario admin / contraseña ${ADMIN} (cambiala en Mi cuenta y cargá tu email)"
echo "  API key para Hermes:  ${API_KEY}"
echo "(quedan guardadas en .env, con permisos 600)"
