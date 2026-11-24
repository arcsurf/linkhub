#!/usr/bin/env bash
# Instala y levanta LinkHub dentro de la VM (Debian/Ubuntu). Uso:  ./deploy/install.sh [hostname]
set -euo pipefail
cd "$(dirname "$0")/.."
HOST="${1:-linkhub.lan}"

need_sudo() { if [[ $EUID -ne 0 ]]; then sudo "$@"; else "$@"; fi; }

if ! command -v docker >/dev/null; then
  echo "Instalando Docker..."
  need_sudo apt-get update -q
  need_sudo apt-get install -y -q docker.io docker-compose git curl ca-certificates
  need_sudo systemctl enable --now docker
fi

if docker compose version >/dev/null 2>&1; then
  COMPOSE=(docker compose)
elif command -v docker-compose >/dev/null; then
  COMPOSE=(docker-compose)
else
  need_sudo apt-get install -y -q docker-compose-plugin || need_sudo apt-get install -y -q docker-compose
  COMPOSE=(docker compose)
fi
if ! docker info >/dev/null 2>&1; then COMPOSE=(sudo "${COMPOSE[@]}"); fi

./scripts/gen-secrets.sh "$HOST"
mkdir -p data && chmod 700 data
# El contenedor corre como uid 10001.
need_sudo chown 10001:10001 data

# Se construye desde "git archive" para que el contexto no incluya data/ (uid 10001, 700):
# docker-compose 1.x y el builder clásico fallan con "can't stat data" aunque esté en .dockerignore.
if git rev-parse --git-dir >/dev/null 2>&1; then
  git archive HEAD | docker build -t linkhub:latest -
else
  docker build -t linkhub:latest .
fi
"${COMPOSE[@]}" up -d --no-build
echo "Esperando a que LinkHub responda..."
for _ in $(seq 60); do
  if "${COMPOSE[@]}" exec -T linkhub python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8080/healthz',timeout=2)" 2>/dev/null; then
    break
  fi
  sleep 2
done

IP=$(hostname -I | awk '{print $1}')
echo
echo "LinkHub está corriendo."
echo "  Panel:  https://${HOST}   (agregá '${IP} ${HOST}' a tu /etc/hosts o a tu DNS local)"
echo "  MCP:    https://${HOST}/mcp"
echo "  Credenciales: grep -E 'ADMIN_PASSWORD|API_KEY' $(pwd)/.env"
echo
echo "Certificado de la CA interna de Caddy (instalalo como confiable en tu PC y en la máquina de Hermes):"
echo "  ${COMPOSE[*]} exec caddy cat /data/caddy/pki/authorities/local/root.crt > linkhub-ca.crt"
