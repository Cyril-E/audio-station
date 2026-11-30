"""Create the versioned GitHub release assets from the Audio Station workspace."""

import argparse
import gzip
import hashlib
from pathlib import Path
import sys
import tarfile


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from audio_station.updates import _version


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="Directory to create the two release assets in")
    parser.add_argument("--matter-casting-bundle", type=Path,
                        help="ARM64 Matter Casting executable and accompanying notices")
    parser.add_argument("--owntone-bundle", type=Path,
                        help="ARM64 OwnTone executable, SQLite extension and license notices")
    args = parser.parse_args()
    version = (ROOT / "VERSION").read_text(encoding="ascii").strip()
    _version(version)
    names = [ROOT / name for name in ("VERSION", "README.md", "LICENSE")]
    for directory in ("audio_station", "deployment", "docs"):
        names.extend(path for path in (ROOT / directory).rglob("*")
                     if "__pycache__" not in path.parts and not path.name.startswith("."))
    files = {path.relative_to(ROOT).as_posix(): path for path in names if path.is_file() and not path.is_symlink()}
    if bundle := args.matter_casting_bundle:
        executable = bundle / "matter-casting"
        notices = list(bundle.glob("*.txt"))
        required_notices = {"connectedhomeip-LICENSE.txt", "connectedhomeip-NOTICE.txt", "SOURCES.txt"}
        if (not required_notices.issubset(notice.name for notice in notices)
                or any(not path.is_file() or path.is_symlink() for path in [executable, *notices])):
            parser.error("Le moteur Matter Casting ARM64 et ses mentions de licence sont requis.")
        for path in (executable, *notices):
            files[f"deployment/matter-casting-arm64/{path.name}"] = path
    if bundle := args.owntone_bundle:
        for name in ("owntone", "owntone-sqlext.so", "COPYING.txt", "SOURCES.txt"):
            path = bundle / name
            if not path.is_file() or path.is_symlink():
                parser.error(f"Le paquet OwnTone ARM64 doit contenir {name}.")
            files[f"deployment/owntone-arm64/{name}"] = path
    args.destination.mkdir(parents=True, exist_ok=True)
    asset = args.destination / f"audio-station-v{version}.tar.gz"

    with asset.open("wb") as output, gzip.GzipFile(fileobj=output, filename="", mode="wb", mtime=0) as compressed:
        with tarfile.open(fileobj=compressed, mode="w", format=tarfile.USTAR_FORMAT) as archive:
            for name, file in sorted(files.items()):
                member = tarfile.TarInfo(name)
                member.size = file.stat().st_size
                with file.open("rb") as contents:
                    archive.addfile(member, contents)

    digest = hashlib.sha256(asset.read_bytes()).hexdigest()
    asset.with_suffix(asset.suffix + ".sha256").write_text(f"{digest}  {asset.name}\n", encoding="ascii")
    print(asset)


if __name__ == "__main__":
    main()
