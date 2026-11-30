# Called by install.sh only when --airplay2 is selected.
airplay2_dir=/usr/local/libexec/audio-station-airplay2
airplay2_environment=/etc/audio-station-airplay2.env
airplay2_unit=/etc/systemd/system/nqptp.service

airplay2_source() {
    local project=$1 revision=$2 digest=$3 directory=$4
    local archive="$directory/source.tar.gz"
    mkdir -p -- "$directory"
    curl -fsSL --proto '=https' --retry 2 --max-time 120 \
        "https://codeload.github.com/mikebrady/$project/tar.gz/$revision" -o "$archive"
    if ! printf '%s  %s\n' "$digest" "$archive" | sha256sum --check --status; then
        printf 'L’empreinte des sources de %s ne correspond pas à la version attendue.\n' "$project" >&2
        return 1
    fi
    tar -xzf "$archive" --strip-components=1 --no-same-owner --no-same-permissions -C "$directory"
}

airplay2_build() {
    local build=$1 desktop=$2
    local options=(--sysconfdir=/etc --with-alsa --with-soxr --with-avahi --with-ssl=openssl --with-airplay-2)
    if [[ -n $desktop ]]; then
        options+=(--with-pulseaudio)
    fi

    airplay2_source nqptp ab8fb67483411640fd7f1e193889482f2421c37c \
        3e90e2ea1f52f5c1559a5a46b2cdadb46ac6532a08a34f8cd7e77aa39f6a90c7 "$build/nqptp"
    airplay2_source shairport-sync 7ce90d89529dd760488f20592a7cbff626672f6c \
        f5b3b66f57197f11526de2e3c1c22e24ed6552e247242bf0ec89e5d3d7410dd5 "$build/shairport-sync"
    (
        cd -- "$build/nqptp"
        autoreconf -fi
        ./configure --prefix=/usr/local
        make -j2
    )
    (
        cd -- "$build/shairport-sync"
        autoreconf -fi
        ./configure "${options[@]}"
        make -j2
    )
}

airplay2_timing_ready() {
    local attempt sockets
    for attempt in {1..20}; do
        if systemctl is-active --quiet nqptp.service; then
            sockets=$(ss -H -lunp 'sport = :319 or sport = :320' | grep -F '"nqptp"' || true)
            if [[ $sockets == *:319\ * && $sockets == *:320\ * ]]; then
                return 0
            fi
        fi
        sleep 0.5
    done
    printf '%s\n' 'NQPTP ne répond pas sur les ports UDP 319 et 320.' >&2
    return 1
}

airplay2_install() {
    local build=$1 desktop=$2
    local receiver="$airplay2_dir/shairport-sync" timing="$airplay2_dir/nqptp"
    local receiver_version timing_version unit_state exec_start
    local dependencies=(build-essential autoconf automake pkg-config curl ca-certificates libpopt-dev libconfig-dev
        libasound2-dev libavahi-client-dev libssl-dev libsoxr-dev libplist-dev libsodium-dev uuid-dev
        libgcrypt20-dev xxd libplist-utils libavutil-dev libavcodec-dev libavformat-dev libswresample-dev)

    unit_state=$(systemctl show -P LoadState nqptp.service)
    if [[ $unit_state != not-found ]]; then
        exec_start=$(systemctl show -P ExecStart nqptp.service)
        if [[ $exec_start != *"path=$timing ;"* ]] || ! "$timing" -V | grep -Fq 'smi11.'; then
            printf '%s\n' 'Une autre installation de NQPTP est déjà configurée. Utilisez le guide de configuration manuelle.' >&2
            return 1
        fi
    fi

    receiver_version=$("$receiver" -V 2>/dev/null || true)
    timing_version=$("$timing" -V 2>/dev/null || true)
    if [[ $receiver_version != 5.6.3-AirPlay2-smi11-* || $timing_version != *smi11. \
          || ( -n $desktop && $receiver_version != *-PulseAudio-* ) ]]; then
        if [[ -n $desktop ]]; then
            dependencies+=(libpulse-dev)
        fi
        printf '%s\n' 'Compilation de Shairport Sync 5.6.3 et NQPTP 1.2.9 pour AirPlay 2.'
        apt-get install -y --no-install-recommends "${dependencies[@]}"
        airplay2_build "$build" "$desktop"
        "$build/shairport-sync/shairport-sync" -V | grep -Fw AirPlay2
        "$build/nqptp/nqptp" -V | grep -F smi11
        install -D -m 0755 "$build/shairport-sync/shairport-sync" "$receiver"
        if [[ $unit_state == not-found ]]; then
            install -D -m 0755 "$build/nqptp/nqptp" "$timing"
        fi
    fi

    if [[ $unit_state == not-found ]]; then
        airplay2_new_unit=1
        install -D -m 0644 "$project/deployment/nqptp.service" "$airplay2_unit"
    fi
    systemctl daemon-reload
    systemctl enable --now nqptp.service
    airplay2_timing_ready

    mkdir -p -- "$build"
    cat > "$build/receiver" <<'SH'
#!/bin/sh
exec /usr/local/libexec/audio-station-airplay2/shairport-sync "$@" --service-type=airplay2
SH
    install -m 0755 "$build/receiver" "$airplay2_dir/receiver"
    printf 'AUDIO_STATION_SHAIRPORT=%s/receiver\n' "$airplay2_dir" > "$build/airplay2.env"
}
