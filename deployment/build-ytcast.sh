#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 1 ]]; then
    printf '%s\n' 'Usage  bash build-ytcast.sh DOSSIER_DE_DESTINATION' >&2
    exit 2
fi

for tool in cargo curl cc protoc python3 sha256sum; do
    if ! command -v "$tool" >/dev/null; then
        printf 'Outil requis pour la compilation : %s\n' "$tool" >&2
        exit 1
    fi
done

commit=58d0e69dc2742af2c1d33fc1da922701330cefd8
sha256=0cdabb7ad9306ce6d378a49e3ca0374a5a3b0cb5c1c5990ef4246828e23c3702
destination=$1
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
archive="$work/ytcast-open.tar.gz"
curl -fSL --retry 2 --proto '=https' \
    "https://codeload.github.com/mthwJsmith/ytcast-open/tar.gz/$commit" -o "$archive"
printf '%s  %s\n' "$sha256" "$archive" | sha256sum --check --status
tar -xzf "$archive" -C "$work"
source_dir="$work/ytcast-open-$commit"

python3 - "$source_dir/src/dial.rs" <<'PY'
from pathlib import Path
import sys

dial = Path(sys.argv[1])
source = dial.read_text(encoding="utf-8")
source = "".join(line for line in source.splitlines(keepends=True) if '.route("/debug/' not in line)
source = source.replace("name = state.device_name,",
                        """name = state.device_name.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;"),""", 1)
source = source.replace(
    """async fn stream_audio(
    axum::extract::Path""",
    """async fn stream_audio(
    ConnectInfo(addr): ConnectInfo<SocketAddr>,
    axum::extract::Path""", 1)
source = source.replace(
    """    // Validate video ID""",
    """    if !addr.ip().is_loopback() {
        return StatusCode::NOT_FOUND.into_response();
    }
    // Validate video ID""", 1)
dial.write_text(source, encoding="utf-8")
PY

(
    cd -- "$source_dir"
    CARGO_PROFILE_RELEASE_LTO=false cargo build --release --locked --jobs "${YTCAST_BUILD_JOBS:-2}"
)
install -D -m 0755 "${CARGO_TARGET_DIR:-$source_dir/target}/release/ytcast-lite" "$destination/ytcast-open"
