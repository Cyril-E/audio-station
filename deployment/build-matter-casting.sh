#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 2 ]]; then
    printf '%s\n' 'Usage  bash build-matter-casting.sh SDK_MATTER BINAIRE_DE_DESTINATION' >&2
    exit 2
fi

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
sdk=$(cd -- "$1" && pwd)
destination=$(realpath -m -- "$2")
commit=abcc720b48c5e59c0edcfe65c516f76ca9448aa3
if [[ $(git -C "$sdk" rev-parse HEAD) != "$commit" ]]; then
    printf '%s\n' 'Utilisez le SDK Connected Home over IP v1.5.1.0.' >&2
    exit 2
fi

example="$sdk/examples/tv-casting-app/linux"
source="$example/simple-app.cpp"
bridge="$example/audio-station-bridge.inc"
if ! git -C "$sdk" diff --quiet HEAD -- "$source" || [[ -e "$bridge" ]]; then
    printf '%s\n' 'Utilisez un exemple Linux sans modification locale.' >&2
    exit 2
fi

work=$(mktemp -d)
cp -- "$source" "$work/simple-app.cpp"
restore() {
    cp -- "$work/simple-app.cpp" "$source"
    rm -f -- "$bridge" "$work/simple-app.cpp"
    rmdir -- "$work"
}
trap restore EXIT
cp -- "$script_dir/matter-casting-bridge.inc" "$bridge"
python3 - "$source" <<'PY'
from pathlib import Path
import sys

source = Path(sys.argv[1])
code = source.read_text(encoding="utf-8")
start = code.index("    CastingPlayerDiscovery::GetInstance()->SetDelegate(")
end = code.index("    chip::Server::GetInstance().Shutdown();", start)
code = code[:start] + "    int result = RunAudioStationCasting();\n\n" + code[end:]
code = code.replace("int main(int argc, char * argv[])", '#include "audio-station-bridge.inc"\n\nint main()')
code = code.replace(
    "    chip::DeviceLayer::PersistedStorage::KeyValueStoreMgrImpl().Init(CHIP_CONFIG_KVS_PATH);",
    '    const char * storage = std::getenv("AUDIO_STATION_MATTER_STORAGE");\n'
    '    if (storage == nullptr || chip::DeviceLayer::PersistedStorage::KeyValueStoreMgrImpl().Init(storage) != CHIP_NO_ERROR)\n'
    '        return 2;',
)
closing = "    return 0;\n}\n"
if not code.endswith(closing):
    raise SystemExit("La fonction principale du SDK Matter a changé.")
code = code.removesuffix(closing) + "    return result;\n}\n"
source.write_text(code, encoding="utf-8")
PY

cd -- "$example"
gn_args=(
    chip_casting_simplified=true chip_build_libshell=false
    chip_config_network_layer_ble=false chip_enable_ble=false chip_enable_openthread=false chip_enable_wifi=false
    matter_enable_tracing_support=false matter_log_json_payload_hex=false matter_log_json_payload_decode_full=false
    is_debug=false symbol_level=0
)
gn gen out/audio-station --args="${gn_args[*]}"
ninja -C out/audio-station -j "${MATTER_BUILD_JOBS:-2}" chip-tv-casting-app
install -D -m 0755 out/audio-station/chip-tv-casting-app "$destination"
