#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 1 ]]; then
    printf '%s\n' 'Usage  bash build-owntone.sh DOSSIER_DE_DESTINATION' >&2
    exit 2
fi

for tool in cc curl make pkg-config python3 sha256sum; do
    if ! command -v "$tool" >/dev/null; then
        printf 'Outil de compilation requis : %s\n' "$tool" >&2
        exit 1
    fi
done

version=29.4
sha256=124f22ede1ab6c5ee256feb4b3a75443e1c15e447829632befe309db2a3bed8c
prefix=/usr/local/libexec/audio-station/owntone
destination=$1
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
archive="$work/owntone.tar.xz"
curl -fsSL --retry 2 --proto '=https' \
    "https://github.com/owntone/owntone-server/releases/download/$version/owntone-$version.tar.xz" -o "$archive"
printf '%s  %s\n' "$sha256" "$archive" | sha256sum --check
tar -xJf "$archive" -C "$work"
source_dir="$work/owntone-$version"

# Keep the HTTP control and stream server local while allowing discovery and
# AirPlay's UDP sockets to use the LAN.
python3 - "$source_dir/src" <<'PY'
from pathlib import Path
import sys

source = Path(sys.argv[1])

def replace_once(path, before, after):
    original = path.read_text(encoding="utf-8")
    if original.count(before) != 1:
        raise SystemExit(f"Le code d’OwnTone a changé dans {path.name}.")
    path.write_text(original.replace(before, after, 1), encoding="utf-8")

option = '    CFG_STR("bind_address", NULL, CFGF_NONE),'
replace_once(source / "conffile.c", option,
             option + '\n    CFG_STR("tcp_bind_address", NULL, CFGF_NONE),')
replace_once(
    source / "misc.c",
    '  bool v6_enabled = cfg_getbool(cfg_getsec(cfg, "general"), "ipv6");\n',
    '''  bool v6_enabled = cfg_getbool(cfg_getsec(cfg, "general"), "ipv6");
  const char *tcp_bind_address = cfg_getstr(cfg_getsec(cfg, "general"), "tcp_bind_address");

  if (type == SOCK_STREAM && tcp_bind_address)
    bind_address = tcp_bind_address;
''',
)
PY

(
    cd -- "$source_dir"
    ./configure --prefix="$prefix" --libdir="$prefix/lib" --with-avahi --with-alsa \
        --without-libwebsockets --disable-webinterface --disable-mpd --disable-spotify \
        --disable-install-systemd --disable-install-conf-file
    make -j "${OWNTONE_BUILD_JOBS:-2}"
    make install DESTDIR="$work/install"
)
install -D -m 0755 "$work/install$prefix/sbin/owntone" "$destination/sbin/owntone"
install -D -m 0644 "$work/install$prefix/lib/owntone/owntone-sqlext.so" \
    "$destination/lib/owntone/owntone-sqlext.so"
