#!/usr/bin/env bash
set -euo pipefail

case "${1:-}" in
    --help|-h)
        printf '%s\n' 'Installation de MAP Station pour Raspberry Pi OS' \
            'Options  --alsa PÉRIPHÉRIQUE  --bluetooth  --airplay2  --desktop UTILISATEUR'
        exit 0 ;;
esac

admin=()
if ((EUID != 0)); then
    admin=(sudo)
fi
if ! command -v python3 >/dev/null; then
    "${admin[@]}" apt-get update
    "${admin[@]}" apt-get install -y python3 ca-certificates
fi

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
curl -fsSL --proto '=https' --max-time 30 \
    https://raw.githubusercontent.com/Cyril-E/audio-station/main/audio_station/updates.py \
    -o "$work/updates.py"
python3 "$work/updates.py" --bootstrap "$work"
"${admin[@]}" bash "$work/source/deployment/install.sh" "$@"
