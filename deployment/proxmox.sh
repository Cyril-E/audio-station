#!/usr/bin/env bash
set -euo pipefail

usage() {
    cat <<'TXT'
Créer un conteneur Audio Station depuis le dépôt ou le paquet extrait.

bash deployment/proxmox.sh [--ctid ID] [--hostname NOM] [--storage STOCKAGE]
                            [--template-storage STOCKAGE] [--template VOLUME]
                            [--bridge PONT] [--vlan ID]

Par défaut, Proxmox choisit un ID libre. Le conteneur audio-station utilise
local-lvm pour son disque, local pour son modèle Debian 13 et vmbr0 avec DHCP.
Exécutez cette commande en tant que root sur le nœud Proxmox.
TXT
}

ctid=
hostname=audio-station
storage=local-lvm
template_storage=local
template=
bridge=vmbr0
vlan=
while (($#)); do
    case "$1" in
        --help|-h) usage; exit 0 ;;
    esac
    if [[ $# -lt 2 || -z $2 || $2 == -* ]]; then
        usage >&2
        exit 2
    fi
    case "$1" in
        --ctid) ctid=$2 ;;
        --hostname) hostname=$2 ;;
        --storage) storage=$2 ;;
        --template-storage) template_storage=$2 ;;
        --template) template=$2 ;;
        --bridge) bridge=$2 ;;
        --vlan) vlan=$2 ;;
        *) usage >&2; exit 2 ;;
    esac
    shift 2
done

if [[ $EUID != 0 ]] || ! command -v pct >/dev/null || ! command -v pveversion >/dev/null; then
    echo "Lancez ce script en tant que root sur un nœud Proxmox VE." >&2
    exit 1
fi
if [[ ! $hostname =~ ^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$ ||
      ! $bridge =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,14}$ ||
      ! $storage =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$ || ! $template_storage =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$ ]]; then
    echo "Vérifiez le nom du conteneur, le pont et les identifiants de stockage." >&2
    exit 2
fi
if [[ -n $vlan ]] && { [[ ! $vlan =~ ^[1-9][0-9]{0,3}$ ]] || ((vlan > 4094)); }; then
    echo "Indiquez un VLAN compris entre 1 et 4094." >&2
    exit 2
fi

architecture=$(dpkg --print-architecture)
case "$architecture" in
    amd64|arm64) ;;
    *) printf 'Architecture non prise en charge : %s\n' "$architecture" >&2; exit 1 ;;
esac
project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
if [[ ! -f $project/deployment/install.sh || ! -f $project/VERSION ]]; then
    echo "Lancez le script depuis un dépôt Audio Station ou un paquet Audio Station extrait." >&2
    exit 1
fi
if [[ -z $ctid ]]; then
    ctid=$(pvesh get /cluster/nextid)
fi
if [[ ! $ctid =~ ^[1-9][0-9]{2,8}$ ]]; then
    echo "Indiquez un identifiant de conteneur Proxmox valide." >&2
    exit 2
fi
if [[ -z $template ]]; then
    pveam update
    filename=$(pveam available --section system | awk -v arch="$architecture" \
        '$2 ~ /^debian-13-standard_/ && $2 ~ ("_" arch "[.]tar[.](zst|xz|gz)$") {print $2}' | sort -V | tail -n 1)
    if [[ -z $filename ]]; then
        printf 'Le catalogue ne contient pas de modèle Debian 13 %s. Fournissez le volume avec --template.\n' "$architecture" >&2
        exit 1
    fi
    template="$template_storage:vztmpl/$filename"
    if ! pveam list "$template_storage" | awk -v volume="$template" '$1 == volume {found=1} END {exit !found}'; then
        pveam download "$template_storage" "$filename"
    fi
fi
case "$template" in
    *_amd64.tar.*) template_arch=amd64 ;;
    *_arm64.tar.*) template_arch=arm64 ;;
    *) template_arch=$architecture ;;
esac
if [[ $template_arch != "$architecture" ]]; then
    printf 'Choisissez un modèle Debian 13 %s correspondant au nœud.\n' "$architecture" >&2
    exit 1
fi

work=$(mktemp -d)
guest_work=
created=0
cleanup() {
    local result=$?
    trap - EXIT
    if [[ $guest_work == /var/tmp/audio-station-install.* ]]; then
        pct exec "$ctid" -- rm -r -- "$guest_work" || true
    fi
    rm -r -- "$work"
    if ((result != 0 && created)); then
        printf 'Installation interrompue. Le conteneur %s est disponible pour le diagnostic.\n' "$ctid" >&2
    fi
    exit "$result"
}
trap cleanup EXIT
tar --exclude='__pycache__' --exclude='*.pyc' -czf "$work/audio-station.tar.gz" -C "$project" \
    VERSION audio_station deployment

network="name=eth0,bridge=$bridge,ip=dhcp,ip6=auto"
if [[ -n $vlan ]]; then
    network+=",tag=$vlan"
fi
pct create "$ctid" "$template" --arch "$architecture" --ostype debian --hostname "$hostname" \
    --unprivileged 1 --features nesting=1 --rootfs "$storage:6" --cores 2 --memory 1024 --swap 512 \
    --net0 "$network" --onboot 1
created=1
pct start "$ctid"
if [[ $(pct exec "$ctid" -- dpkg --print-architecture) != "$architecture" ]]; then
    echo "L’architecture du conteneur diffère de celle du nœud." >&2
    exit 1
fi
guest_work=$(pct exec "$ctid" -- mktemp -d /var/tmp/audio-station-install.XXXXXX)
pct push "$ctid" "$work/audio-station.tar.gz" "$guest_work/audio-station.tar.gz" --perms 0600
pct exec "$ctid" -- tar -xzf "$guest_work/audio-station.tar.gz" -C "$guest_work"
pct exec "$ctid" -- env DEBIAN_FRONTEND=noninteractive bash "$guest_work/deployment/install.sh" --lxc
pct exec "$ctid" -- systemctl is-active --quiet audio-station.service
pct exec "$ctid" -- curl --noproxy '*' --fail --silent --show-error --retry 8 --retry-connrefused \
    --retry-delay 1 --max-time 3 http://127.0.0.1:8080/api/auth/session >/dev/null

address=$(pct exec "$ctid" -- ip -4 -o addr show dev eth0 scope global | awk 'NR == 1 {sub(/\/.*/, "", $4); print $4}')
printf 'Ouvrez http://%s:8080 depuis le réseau.\n' "${address:-$hostname.local}"
printf 'Compte station. Code initial : pct exec %s -- cat /var/lib/audio-station/access-code\n' "$ctid"
