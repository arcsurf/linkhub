#!/usr/bin/env bash
# Crea en Proxmox VE una VM Debian 12 (cloud-init) lista para LinkHub, con Docker instalado.
# Se ejecuta EN EL HOST PROXMOX como root:
#
#   VMID=210 NAME=linkhub STORAGE=local-lvm BRIDGE=vmbr0 IP=dhcp \
#   SSH_KEY_FILE=/root/.ssh/id_ed25519.pub ./create-vm.sh
#
# Para IP fija: IP=192.168.0.50/24 GW=192.168.0.1
set -euo pipefail

VMID="${VMID:-210}"
NAME="${NAME:-linkhub}"
STORAGE="${STORAGE:-local-lvm}"          # disco de la VM
SNIPPETS_STORAGE="${SNIPPETS_STORAGE:-local}"  # storage con contenido "snippets" habilitado
BRIDGE="${BRIDGE:-vmbr0}"
CORES="${CORES:-2}"
MEMORY="${MEMORY:-2048}"
DISK_GB="${DISK_GB:-16}"
IP="${IP:-dhcp}"
GW="${GW:-}"
CI_USER="${CI_USER:-linkhub}"
SSH_KEY_FILE="${SSH_KEY_FILE:-/root/.ssh/id_rsa.pub}"
IMAGE_URL="${IMAGE_URL:-https://cloud.debian.org/images/cloud/bookworm/latest/debian-12-genericcloud-amd64.qcow2}"
IMAGE_DIR="${IMAGE_DIR:-/var/lib/vz/template/iso}"

die() { echo "ERROR: $*" >&2; exit 1; }
command -v qm >/dev/null || die "esto se corre en el host Proxmox (no encuentro 'qm')"
[[ $EUID -eq 0 ]] || die "ejecutalo como root"
qm status "$VMID" >/dev/null 2>&1 && die "ya existe una VM con VMID=$VMID"
[[ -f "$SSH_KEY_FILE" ]] || die "no encuentro la clave pública SSH en $SSH_KEY_FILE (usá SSH_KEY_FILE=...)"

pvesm status --content snippets 2>/dev/null | awk 'NR>1{print $1}' | grep -qx "$SNIPPETS_STORAGE" \
  || die "el storage '$SNIPPETS_STORAGE' no tiene habilitado el contenido 'snippets' (Datacenter → Storage → Edit → Content)"
SNIPPETS_PATH=$(pvesm path "${SNIPPETS_STORAGE}:snippets/x" | sed 's|/x$||')
mkdir -p "$SNIPPETS_PATH" "$IMAGE_DIR"

IMG="$IMAGE_DIR/$(basename "$IMAGE_URL")"
if [[ ! -f "$IMG" ]]; then
  echo "Descargando imagen Debian 12..."
  wget -q --show-progress -O "$IMG.part" "$IMAGE_URL" && mv "$IMG.part" "$IMG"
fi

USERDATA="$SNIPPETS_PATH/linkhub-$VMID-user.yaml"
cat > "$USERDATA" <<EOF
#cloud-config
hostname: ${NAME}
manage_etc_hosts: true
users:
  - name: ${CI_USER}
    groups: [sudo, docker]
    shell: /bin/bash
    sudo: "ALL=(ALL) NOPASSWD:ALL"
    ssh_authorized_keys:
      - $(cat "$SSH_KEY_FILE")
package_update: true
packages: [qemu-guest-agent, git, curl, ca-certificates, docker.io, docker-compose, unattended-upgrades]
runcmd:
  - [systemctl, enable, --now, qemu-guest-agent]
  - [systemctl, enable, --now, docker]
  - [usermod, -aG, docker, ${CI_USER}]
  - [mkdir, -p, /opt/linkhub]
  - [chown, "${CI_USER}:${CI_USER}", /opt/linkhub]
EOF

echo "Creando VM $VMID ($NAME)..."
qm create "$VMID" --name "$NAME" --ostype l26 --cores "$CORES" --memory "$MEMORY" \
  --cpu host --agent enabled=1 --net0 "virtio,bridge=${BRIDGE}" --scsihw virtio-scsi-single \
  --serial0 socket --vga serial0
qm set "$VMID" --scsi0 "${STORAGE}:0,import-from=${IMG},discard=on,ssd=1"
qm resize "$VMID" scsi0 "${DISK_GB}G"
qm set "$VMID" --ide2 "${STORAGE}:cloudinit" --boot order=scsi0
if [[ "$IP" == "dhcp" ]]; then
  qm set "$VMID" --ipconfig0 ip=dhcp
else
  [[ -n "$GW" ]] || die "con IP fija también hace falta GW"
  qm set "$VMID" --ipconfig0 "ip=${IP},gw=${GW}"
fi
qm set "$VMID" --cicustom "user=${SNIPPETS_STORAGE}:snippets/$(basename "$USERDATA")"
qm set "$VMID" --onboot 1
qm start "$VMID"

echo
echo "VM $VMID creada y arrancando. En 2-3 minutos cloud-init termina de instalar Docker."
echo "IP (cuando el agente arranque):  qm guest cmd $VMID network-get-interfaces"
echo "Después, desde tu máquina:"
echo "  ssh ${CI_USER}@<ip-de-la-vm>"
echo "  git clone https://github.com/arcsurf/linkhub.git /opt/linkhub && cd /opt/linkhub"
echo "  ./deploy/install.sh linkhub.lan"
