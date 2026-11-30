#!/usr/bin/env bash
set -euo pipefail

usage() {
    cat <<'TXT'
sudo bash deployment/install.sh [--alsa PÉRIPHÉRIQUE] [--bluetooth] [--airplay2]
sudo bash deployment/install.sh --desktop UTILISATEUR [--airplay2]

Sans option, Audio Station est installé en service système avec ALSA.
Avec --desktop, il démarre à l’ouverture du bureau de l’utilisateur et utilise sa sortie audio.
Avec --bluetooth en mode Lite, il installe le récepteur audio Bluetooth.
Avec --airplay2, il installe le récepteur et le service de synchronisation AirPlay 2.
Les réglages matériels et réseau sont dans /etc/audio-station.env.
TXT
}

desktop_user=
alsa_device=
bluetooth=0
airplay2=0
while (($#)); do
    case "$1" in
        --help|-h) usage; exit 0 ;;
        --desktop)
            [[ $# -ge 2 && -z $desktop_user && -n $2 && $2 != -* ]] || { usage; exit 2; }
            desktop_user=$2 ;;
        --alsa)
            [[ $# -ge 2 && -z $alsa_device && $2 =~ ^[A-Za-z0-9_:.=,+-]+$ && $2 != -* ]] || { usage; exit 2; }
            alsa_device=$2 ;;
        --bluetooth) bluetooth=1; shift; continue ;;
        --airplay2) airplay2=1; shift; continue ;;
        *) usage; exit 2 ;;
    esac
    shift 2
done
if [[ -n $desktop_user ]] && { [[ -n $alsa_device ]] || ((bluetooth)); }; then
    usage
    exit 2
fi
if [[ $EUID != 0 ]] || ! command -v apt-get >/dev/null || ! command -v systemctl >/dev/null; then
    echo "Lancez cet installateur avec sudo sur Raspberry Pi OS." >&2
    exit 1
fi
exec 9>>/run/audio-station-install.lock
if ! flock -n 9; then
    echo "Une installation Audio Station est déjà en cours." >&2
    exit 1
fi
if [[ -n $desktop_user ]]; then
    if ! account=$(getent passwd "$desktop_user"); then
        echo "Ce compte utilisateur n’existe pas." >&2
        exit 2
    fi
    IFS=: read -r _ _ desktop_uid desktop_gid _ desktop_home _ <<< "$account"
    if [[ $desktop_uid -lt 1000 || ! -d $desktop_home ]]; then
        echo "Indiquez le compte qui ouvre le bureau du Pi." >&2
        exit 2
    fi
fi

project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
install_dir=/opt/audio-station
mode_file=/etc/audio-station.mode
version=$(cat "$project/VERSION")
if [[ ! $version =~ ^(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})$ ]]; then
    echo "Le fichier VERSION ne contient pas une version valide." >&2
    exit 1
fi
mode=${desktop_user:+desktop:$desktop_user}
mode=${mode:-lite}
if [[ -f $mode_file && $(cat "$mode_file") != "$mode" ]]; then
    echo "Une installation Audio Station utilise déjà un autre mode. Voir le guide de migration dans le README." >&2
    exit 1
fi

units=(mpd.socket mpd.service shairport-sync.service)
for unit in "${units[@]}"; do
    if systemctl is-active --quiet "$unit" || systemctl is-enabled --quiet "$unit" 2>/dev/null; then
        echo "Le service $unit est déjà utilisé. Audio Station a besoin de gérer sa propre instance." >&2
        echo "Consultez la section sur les services existants dans le README." >&2
        exit 1
    fi
done

bluealsa_override=/etc/systemd/system/bluealsa.service.d/90-audio-station.conf
if ((bluetooth)) && [[ ! -f $bluealsa_override ]]; then
    for unit in bluealsa.service bluealsa-aplay.service; do
        if systemctl is-active --quiet "$unit" || systemctl is-enabled --quiet "$unit" 2>/dev/null; then
            echo "Le service $unit est déjà utilisé. Arrêtez et désactivez cette instance avant de confier le Bluetooth à Audio Station." >&2
            exit 1
        fi
    done
fi

packages=(python3 python3-cryptography mpd shairport-sync avahi-daemon avahi-utils alsa-utils cifs-utils nfs-common acl)
if [[ -n $desktop_user ]]; then
    packages+=(chromium pulseaudio-utils)
fi
if ((bluetooth)); then
    packages+=(bluez bluez-alsa-utils rfkill python3-dbus python3-gi)
fi
architecture=$(dpkg --print-architecture)
owntone_bundle="$project/deployment/owntone-arm64"
owntone_runtime=(libavformat61 libavcodec61 libavutil59 libavfilter10 libgpg-error0 libgcrypt20
                 libplist-2.0-4 libjson-c5 libevent-pthreads-2.1-7t64 libevent-2.1-7t64 libxml2
                 libsodium23 libcurl4t64 libconfuse2 zlib1g libavahi-common3 libavahi-client3
                 libasound2t64 libsqlite3-0 libunistring5 libmount1 libuuid1)
owntone_available=0
apt-get update
apt-get install -y "${packages[@]}"
if [[ $architecture == arm64 && -f $owntone_bundle/owntone && -f $owntone_bundle/owntone-sqlext.so ]]; then
    if apt-get --simulate install --no-upgrade "${owntone_runtime[@]}" >/dev/null 2>&1; then
        apt-get install -y --no-upgrade "${owntone_runtime[@]}"
        owntone_available=1
    else
        printf '%s\n' 'Le moteur OwnTone fourni nécessite les bibliothèques de Raspberry Pi OS Trixie.' >&2
    fi
fi
for unit in "${units[@]}"; do
    if [[ $(systemctl show -P LoadState "$unit") == loaded ]]; then
        systemctl disable --now "$unit"
    fi
done
systemctl enable --now avahi-daemon.service

if ((bluetooth)); then
    systemctl disable --now bluealsa-aplay.service
    install -D -m 0644 "$project/deployment/bluealsa-audio-station.conf" "$bluealsa_override"
    install -D -m 0644 "$project/deployment/audio-station-bluetooth.conf" \
        /etc/systemd/system/audio-station.service.d/90-bluetooth.conf
    systemctl daemon-reload
    systemctl enable --now bluetooth.service
    rfkill unblock bluetooth
    systemctl restart bluealsa.service
    systemctl enable bluealsa.service
fi

# Prepare a complete tree before replacing the installed application.
build_dir=$(mktemp -d /opt/.audio-station.XXXXXX)
staged="$build_dir/app"
previous="$build_dir/previous"
switching=0
airplay2_selected=0
airplay2_new_unit=0
cleanup() {
    local result=$?
    trap - EXIT
    if ((result != 0 && airplay2_selected)); then
        if [[ -f $build_dir/previous-airplay2.env ]]; then
            install -m 0644 "$build_dir/previous-airplay2.env" "$airplay2_environment"
        else
            rm -f -- "$airplay2_environment"
        fi
    fi
    if ((result != 0 && airplay2_new_unit)); then
        systemctl disable --now nqptp.service || true
        rm -f -- "$airplay2_unit"
        systemctl daemon-reload || true
    fi
    if ((result != 0 && switching)); then
        if [[ -d $previous ]]; then
            rm -rf -- "$install_dir"
            mv -- "$previous" "$install_dir"
            if [[ -z $desktop_user ]]; then
                systemctl restart audio-station.service || true
            fi
        fi
    fi
    rm -rf -- "$build_dir"
    exit "$result"
}
trap cleanup EXIT

if ((airplay2)); then
    source "$project/deployment/airplay2.sh"
    airplay2_install "$build_dir/airplay2" "$desktop_user"
fi

install -d -m 0755 "$staged"
while IFS= read -r -d '' file; do
    install -D -m 0644 "$file" "$staged/${file#"$project/"}"
done < <(find "$project/audio_station" -type f ! -path '*/__pycache__/*' -print0)
install -m 0644 "$project/VERSION" "$staged/VERSION"
install -m 0644 "$project/deployment/build-ytcast.sh" "$staged/build-ytcast.sh"
install -m 0644 "$project/deployment/build-owntone.sh" "$staged/build-owntone.sh"
install -m 0644 "$project/deployment/build-matter-casting.sh" "$staged/build-matter-casting.sh"
install -m 0644 "$project/deployment/matter-casting-bridge.inc" "$staged/matter-casting-bridge.inc"
matter_bundle="$project/deployment/matter-casting-arm64"
if [[ $architecture == arm64 && -f $matter_bundle/matter-casting ]]; then
    if /lib/ld-linux-aarch64.so.1 --list "$matter_bundle/matter-casting" >/dev/null 2>&1; then
        install -D -m 0755 "$matter_bundle/matter-casting" "$staged/libexec/matter-casting"
        install -d -m 0755 "$staged/licenses/matter-casting"
        install -m 0644 "$matter_bundle"/*.txt "$staged/licenses/matter-casting/"
    else
        printf '%s\n' 'Le moteur Matter Casting fourni nécessite des bibliothèques plus récentes.' >&2
    fi
fi
if ((owntone_available)); then
    if /lib/ld-linux-aarch64.so.1 --list "$owntone_bundle/owntone" >/dev/null 2>&1 &&
       /lib/ld-linux-aarch64.so.1 --list "$owntone_bundle/owntone-sqlext.so" >/dev/null 2>&1; then
        install -D -m 0755 "$owntone_bundle/owntone" "$staged/libexec/owntone/sbin/owntone"
        install -D -m 0644 "$owntone_bundle/owntone-sqlext.so" "$staged/libexec/owntone/lib/owntone/owntone-sqlext.so"
        install -D -m 0644 "$owntone_bundle/COPYING.txt" "$staged/licenses/owntone/COPYING.txt"
        install -m 0644 "$owntone_bundle/SOURCES.txt" "$staged/licenses/owntone/SOURCES.txt"
    else
        printf '%s\n' 'Les bibliothèques installées sont incompatibles avec le moteur OwnTone fourni.' >&2
    fi
fi
if [[ -n $desktop_user ]]; then
    install -m 0755 "$project/deployment/start-desktop" "$staged/start-desktop"
fi
(
    cd -- "$staged"
    python3 -B -c 'import audio_station.server; import audio_station.updates'
)

if [[ ! -f /etc/audio-station.env ]]; then
    cat > /etc/audio-station.env <<ENV
AUDIO_STATION_NAME=Cuisine
AUDIO_STATION_PORT=8080
AUDIO_STATION_ALSA=${alsa_device:-default}
AUDIO_STATION_MUSIC=/srv/audio-station/music
ENV
    chmod 0644 /etc/audio-station.env
elif [[ -n $alsa_device ]]; then
    sed -i '/^AUDIO_STATION_ALSA=/d' /etc/audio-station.env
    printf 'AUDIO_STATION_ALSA=%s\n' "$alsa_device" >> /etc/audio-station.env
fi
if ((bluetooth)); then
    sed -i '/^[[:space:]]*AUDIO_STATION_BLUETOOTH[[:space:]]*=/d' /etc/audio-station.env
    printf 'AUDIO_STATION_BLUETOOTH=1\n' >> /etc/audio-station.env
fi
if [[ ! -d /srv/audio-station/music ]]; then
    install -d -m 0755 /srv/audio-station/music
fi

if [[ -z $desktop_user ]] && ! id audio-station >/dev/null 2>&1; then
    useradd --system --user-group --home-dir /var/lib/audio-station --shell /usr/sbin/nologin audio-station
fi
imports=/srv/audio-station/music/audio-station-imports
case $(findmnt --noheadings --output FSTYPE --target /srv/audio-station/music) in
    autofs|cifs|smb3|nfs|nfs4|9p|ceph|fuse.glusterfs|fuse.sshfs) ;;
    *)
        if [[ ! -e $imports && ! -L $imports ]]; then
            library_user=${desktop_user:-audio-station}
            install -d -m 0700 -o "$library_user" -g "$(id -gn "$library_user")" "$imports"
        fi ;;
esac
for spool in /var/spool/audio-station-updates /var/spool/audio-station-smb; do
    install -d -o root -g root -m 0700 "$spool"
    setfacl -b "$spool"
    setfacl -m "u:${desktop_user:-audio-station}:rwx" "$spool"
done
for unit in audio-station-update.service audio-station-update.path audio-station-smb.service audio-station-smb.path; do
    install -D -m 0644 "$project/deployment/$unit" "/etc/systemd/system/$unit"
done

if ((airplay2)); then
    if [[ -f $airplay2_environment ]]; then
        cp -- "$airplay2_environment" "$build_dir/previous-airplay2.env"
    fi
    airplay2_selected=1
    install -m 0644 "$build_dir/airplay2/airplay2.env" "$airplay2_environment"
fi

switching=1
if [[ -d $install_dir ]]; then
    mv -- "$install_dir" "$previous"
fi
mv -- "$staged" "$install_dir"

if [[ -n $desktop_user ]]; then
    install -D -m 0644 "$project/deployment/audio-station-desktop.service" /etc/systemd/user/audio-station-desktop.service
    runuser -u "$desktop_user" -- mkdir -p "$desktop_home/.config/autostart"
    runuser -u "$desktop_user" -- test -w "$desktop_home/.config/autostart"
    runuser -u "$desktop_user" -- tee "$desktop_home/.config/autostart/audio-station.desktop"         < "$project/deployment/audio-station.desktop" >/dev/null
    session_runtime="/run/user/$desktop_uid"
    if [[ -S $session_runtime/bus ]]; then
        desktop_systemctl=(runuser -u "$desktop_user" -- env "XDG_RUNTIME_DIR=$session_runtime"
            "DBUS_SESSION_BUS_ADDRESS=unix:path=$session_runtime/bus" systemctl --user)
        "${desktop_systemctl[@]}" daemon-reload
        "${desktop_systemctl[@]}" try-restart audio-station-desktop.service
    fi
    printf '%s\n' "Au prochain démarrage du bureau, ouvrez http://$(hostname).local:8080."         "Pour le démarrer maintenant, lancez $install_dir/start-desktop dans le terminal du bureau."         "Identifiant station. Code dans ~/.local/state/audio-station/access-code pour le compte du bureau."
else
    install -D -m 0644 "$project/deployment/audio-station.service" /etc/systemd/system/audio-station.service
    systemctl daemon-reload
    systemctl enable audio-station.service
    systemctl restart audio-station.service
    printf '%s\n' "Ouvrez http://$(hostname).local:8080 depuis le réseau."         "Identifiant station. Lisez le code avec sudo cat /var/lib/audio-station/access-code."
fi
printf '%s\n' "$mode" > "$mode_file"
systemctl daemon-reload
systemctl enable --now audio-station-update.path audio-station-smb.path
if ((airplay2)); then
    printf '%s\n' 'AirPlay 2 est configuré. Sélectionnez la station depuis le centre de contrôle de l’iPhone.'
fi
