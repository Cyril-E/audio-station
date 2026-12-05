"""Verified releases from the MAP Station GitHub repository."""

import argparse
from dataclasses import dataclass
import hashlib
import http.client
import json
import logging
import os
from pathlib import Path, PurePosixPath
import pwd
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


LOG = logging.getLogger(__name__)
REPOSITORY = "Cyril-E/audio-station"
RELEASE_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
DOWNLOADS = f"https://github.com/{REPOSITORY}/releases/download"
DOWNLOAD_HOSTS = {"api.github.com", "github.com", "release-assets.githubusercontent.com",
                  "objects.githubusercontent.com"}
VERSION_PATTERN = re.compile(r"(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})")
MAX_RELEASE = 24 * 1024 * 1024
MAX_EXTRACTED = 48 * 1024 * 1024
MAX_FILES = 4096
CACHE_TTL = 180
INSTALL_TIMEOUT = 480
REQUEST_DIR = Path("/var/spool/audio-station-updates")
UPDATE_DIR = Path("/var/lib/audio-station-updates")
UPDATE_STATUS = UPDATE_DIR / "status.json"
UPDATE_PATH = Path("/etc/systemd/system/audio-station-update.path")
MODE_FILE = Path("/etc/audio-station.mode")
REQUEST_NAME = "update-request.json"
PROJECT_DIR = Path(__file__).resolve().parent.parent
VERSION_FILE = PROJECT_DIR / "VERSION"
APP_VERSION = VERSION_FILE.read_text(encoding="ascii").strip() if __package__ else "0.0.0"
_CACHE_LOCK = threading.Lock()
_cached_at = float("-inf")
_cached_release = None
_cached_error = ""


class UpdateError(ValueError):
    pass


@dataclass(frozen=True)
class Release:
    version: str
    asset: str
    size: int
    digest: str | None


def current_version():
    return APP_VERSION


def _version(value):
    if not isinstance(value, str) or not (match := VERSION_PATTERN.fullmatch(value)):
        raise UpdateError("Version invalide.")
    return tuple(int(part) for part in match.groups())


class _DownloadRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        location = urlsplit(newurl)
        if location.scheme != "https" or location.netloc not in DOWNLOAD_HOSTS:
            raise UpdateError("Redirection GitHub inattendue.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = build_opener(_DownloadRedirect())


def _open(url, *, metadata=False):
    headers = {"User-Agent": "Audio-Station", "Accept": "application/vnd.github+json"} if metadata else {
        "User-Agent": "Audio-Station", "Accept": "application/octet-stream"
    }
    try:
        return _OPENER.open(Request(url, headers=headers), timeout=8)
    except HTTPError as error:
        if error.code == 404:
            raise UpdateError("Publication GitHub introuvable.") from error
        raise UpdateError(f"GitHub a répondu avec le code HTTP {error.code}.") from error
    except (OSError, URLError) as error:
        raise UpdateError("Impossible de joindre GitHub.") from error


def _read_limited(response, size):
    data = _read(response, size + 1)
    if len(data) > size:
        raise UpdateError("Réponse GitHub trop volumineuse.")
    return data


def _read(response, size):
    try:
        return response.read(size)
    except (http.client.HTTPException, OSError) as error:
        raise UpdateError("Le téléchargement depuis GitHub a été interrompu.") from error


def _find_release():
    with _open(RELEASE_API, metadata=True) as response:
        metadata = _read_limited(response, 1024 * 1024)
    try:
        release = json.loads(metadata)
        tag = release["tag_name"]
        if not isinstance(tag, str) or not tag.startswith("v") or release.get("draft") or release.get("prerelease"):
            raise UpdateError("Aucune version stable publiée.")
        version = tag[1:]
        _version(version)
        asset_name = f"audio-station-{tag}.tar.gz"
        asset = next(asset for asset in release["assets"]
                     if asset.get("name") == asset_name and asset.get("state") == "uploaded")
        size = asset["size"]
        digest = asset.get("digest")
    except (KeyError, TypeError, AttributeError, StopIteration, json.JSONDecodeError, UnicodeError) as error:
        raise UpdateError("La publication GitHub ne contient pas le paquet MAP Station.") from error
    if type(size) is not int or not 0 < size <= MAX_RELEASE:
        raise UpdateError("Taille du paquet GitHub invalide.")
    if digest is not None:
        if not isinstance(digest, str) or not re.fullmatch(r"sha256:[0-9a-f]{64}", digest):
            raise UpdateError("Empreinte du paquet GitHub invalide.")
        digest = digest.removeprefix("sha256:")
    return Release(version, asset_name, size, digest)


def _latest():
    global _cached_at, _cached_release, _cached_error
    with _CACHE_LOCK:
        if time.monotonic() - _cached_at >= CACHE_TTL:
            try:
                _cached_release, _cached_error = _find_release(), ""
            except (UpdateError, OSError) as error:
                _cached_release, _cached_error = None, str(error)
            _cached_at = time.monotonic()
        return _cached_release, _cached_error


def _download(release, target):
    url = f"{DOWNLOADS}/v{release.version}/{release.asset}"
    expected = release.digest
    if expected is None:
        with _open(url + ".sha256") as response:
            digest = _read_limited(response, 256)
        match = re.fullmatch(rb"([0-9a-f]{64})[ \t]+\*?" + re.escape(release.asset.encode()) + rb"\r?\n?", digest)
        if match is None:
            raise UpdateError("Le fichier de contrôle SHA-256 est invalide.")
        expected = match[1].decode("ascii")

    received = 0
    sha256 = hashlib.sha256()
    with _open(url) as response, target.open("xb") as output:
        while block := _read(response, 64 * 1024):
            received += len(block)
            if received > release.size:
                raise UpdateError("Le paquet reçu dépasse la taille publiée.")
            sha256.update(block)
            output.write(block)
    if received != release.size or sha256.hexdigest() != expected:
        raise UpdateError("Le paquet reçu ne correspond pas à l’empreinte publiée.")


def _extract(archive, project, release):
    project.mkdir(mode=0o700)
    total_size = 0
    try:
        with tarfile.open(archive, "r:gz") as tar:
            for index, member in enumerate(tar):
                path = PurePosixPath(member.name)
                if (index >= MAX_FILES or path.is_absolute() or ".." in path.parts
                        or not path.parts or "\\" in member.name
                        or path.parts[0] not in {"audio_station", "deployment", "docs", "VERSION", "README.md", "LICENSE"}):
                    raise UpdateError("Chemin invalide dans le paquet MAP Station.")
                target = project.joinpath(*path.parts)
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                total_size += member.size
                if not member.isreg() or member.size < 0 or total_size > MAX_EXTRACTED:
                    raise UpdateError("Type ou taille de fichier invalide dans le paquet.")
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as file, tar.extractfile(member) as content:
                    shutil.copyfileobj(content, file)
    except (tarfile.TarError, OSError, EOFError) as error:
        raise UpdateError("Le paquet MAP Station ne peut pas être extrait.") from error
    if (not (project / "deployment/install.sh").is_file()
            or not (project / "audio_station/server.py").is_file()
            or not (project / "VERSION").is_file()
            or (project / "VERSION").read_bytes() != f"{release.version}\n".encode("ascii")):
        raise UpdateError("Le contenu du paquet ne correspond pas à la version publiée.")


def _installation():
    try:
        mode = MODE_FILE.read_text(encoding="utf-8").strip()
        if mode in {"lite", "lxc"}:
            return pwd.getpwnam("audio-station").pw_uid, ["--lxc"] if mode == "lxc" else []
        if mode.startswith("desktop:"):
            user = mode.removeprefix("desktop:")
            account = pwd.getpwnam(user)
            if account.pw_uid >= 1000:
                return account.pw_uid, ["--desktop", user]
    except (OSError, UnicodeError, KeyError):
        pass
    return None


def _can_install(state_dir, installation):
    return (state_dir is not None and installation is not None and installation[0] == os.geteuid()
            and UPDATE_PATH.is_file() and os.access(REQUEST_DIR, os.W_OK | os.X_OK))


def _boot_marker():
    try:
        boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
        init_start = Path("/proc/1/stat").read_text().rsplit(")", 1)[1].split()[19]
    except (OSError, IndexError):
        return ""
    return f"{boot}:{init_start}"


def _job_status():
    try:
        result = json.loads(UPDATE_STATUS.read_bytes())
    except (OSError, ValueError):
        result = {}
    if not isinstance(result, dict):
        result = {}
    timestamp = result.get("timestamp", 0)
    if (result.get("status") == "installing" and isinstance(timestamp, (int, float))
            and time.time() - timestamp <= INSTALL_TIMEOUT + 90):
        return "installing", result.get("message", "")
    if (result.get("status") == "restarting" and isinstance(timestamp, (int, float))
            and time.time() - timestamp <= 60 and result.get("boot") == _boot_marker()):
        return "restarting", result.get("message", "")
    if (REQUEST_DIR / REQUEST_NAME).exists():
        return "queued", "Mise à jour en attente."
    if result.get("status") == "installing":
        return "error", "L’installation a été interrompue."
    if result.get("status") in {"installed", "error", "restart_error"}:
        return result["status"], result.get("message", "")
    return "idle", ""


def restart_status(state_dir, *, demo=False):
    installation = _installation() if not demo else None
    if not _can_install(state_dir, installation):
        return {"target": None, "busy": False, "pending": False, "error": ""}
    status, message = _job_status()
    target = "container" if installation[1] == ["--lxc"] else "station"
    return {"target": target, "busy": status in {"queued", "installing", "restarting"},
            "pending": status == "restarting", "error": message if status == "restart_error" else ""}


def update_status(state_dir, *, demo=False):
    if demo:
        return {"version": current_version(), "latest": None, "available": False,
                "canInstall": False, "status": "idle",
                "message": "Les mises à jour sont disponibles sur le Raspberry Pi."}
    can_install = _can_install(state_dir, _installation())
    status, message = _job_status() if can_install else ("idle", "")
    release, network_error = _latest()
    latest = release.version if release else None
    available = bool(latest and _version(latest) > _version(current_version()))
    if available and not can_install:
        message = "Installez la nouvelle version avec la commande GitHub sur la station."
    if status == "restart_error":
        status, message = "idle", ""
    return {"version": current_version(), "latest": latest, "available": available,
            "canInstall": can_install, "status": status, "message": message or network_error}


def _enqueue(request):
    if _job_status()[0] in {"queued", "installing", "restarting"}:
        raise UpdateError("Une mise à jour ou un redémarrage est déjà en cours.")
    request_path = REQUEST_DIR / REQUEST_NAME
    with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=REQUEST_DIR, delete=False) as file:
        try:
            json.dump(request, file)
            file.flush()
            os.fsync(file.fileno())
            os.link(file.name, request_path)
        except FileExistsError as error:
            raise UpdateError("Une mise à jour ou un redémarrage est déjà en attente.") from error
        finally:
            Path(file.name).unlink(missing_ok=True)


def request_update(state_dir, data, *, demo=False):
    if demo or not _can_install(state_dir, _installation()):
        raise UpdateError("Le service de mise à jour n’est pas disponible sur cette station.")
    expected = data.get("version")
    _version(expected)
    state = update_status(state_dir)
    if not state["available"] or expected != state["latest"]:
        raise UpdateError("Cette version n’est plus la mise à jour stable proposée.")
    _enqueue({"version": expected})
    return {**state, "status": "queued", "message": "Mise à jour en attente."}


def request_restart(state_dir, *, demo=False):
    status = restart_status(state_dir, demo=demo)
    if not status["target"]:
        raise UpdateError("Le redémarrage est indisponible sur cette station.")
    _enqueue({"action": "restart"})
    return {**status, "busy": True, "pending": True, "error": ""}


def _take_request(expected_uid):
    directory_fd = os.open(REQUEST_DIR, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    present = True
    try:
        if os.fstat(directory_fd).st_uid != 0:
            raise UpdateError("Le dossier des mises à jour doit appartenir à root.")
        try:
            file_fd = os.open(REQUEST_NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
        except FileNotFoundError:
            present = False
            return None
        except OSError as error:
            raise UpdateError("La demande de mise à jour est illisible.") from error
        with os.fdopen(file_fd, "rb") as file:
            info = os.fstat(file.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != expected_uid or info.st_size > 256:
                raise UpdateError("La demande de mise à jour est invalide.")
            try:
                request = json.loads(file.read(257))
            except (ValueError, RecursionError) as error:
                raise UpdateError("La demande de mise à jour est invalide.") from error
        if request == {"action": "restart"}:
            return "restart"
        version = request.get("version") if isinstance(request, dict) else None
        _version(version)
        return version
    finally:
        try:
            if present:
                os.unlink(REQUEST_NAME, dir_fd=directory_fd)
        except (FileNotFoundError, IsADirectoryError):
            pass
        finally:
            os.close(directory_fd)


def _write_status(status, message, **details):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=UPDATE_DIR, delete=False) as file:
        try:
            json.dump({"status": status, "message": message, "timestamp": time.time(), **details},
                      file, ensure_ascii=False)
            file.flush()
            os.fchmod(file.fileno(), 0o644)
            os.replace(file.name, UPDATE_STATUS)
        finally:
            Path(file.name).unlink(missing_ok=True)


def _restart(options):
    if options == ["--lxc"]:
        container = subprocess.run(["/usr/bin/systemd-detect-virt", "--container"], capture_output=True,
                                   text=True, timeout=5)
        if container.returncode or container.stdout.strip() != "lxc":
            raise UpdateError("Le système ne reconnaît pas le conteneur LXC.")
    _write_status("restarting", "Redémarrage en cours…", boot=_boot_marker())
    subprocess.run(
        ["/usr/bin/systemd-run", "--quiet", "--collect", "--unit=audio-station-reboot",
         "--on-active=3s", "--timer-property=AccuracySec=1s", "/usr/bin/systemctl", "--no-block", "reboot"],
        check=True, timeout=10,
    )


def run_installer():
    if os.geteuid() != 0:
        raise UpdateError("Cette commande nécessite les droits d’administration.")
    installation = _installation()
    if installation is None:
        raise UpdateError("Ce Pi ne peut pas appliquer les mises à jour depuis l’interface.")
    owner, options = installation

    version = None
    try:
        _write_status("installing", "Traitement de la demande…")
        version = _take_request(owner)
        if version is None:
            _write_status("idle", "")
            return
        if version == "restart":
            _restart(options)
            return
        _write_status("installing", "Vérification de la publication GitHub.")
        release = _find_release()
        if version != release.version or _version(version) <= _version(current_version()):
            raise UpdateError("La version demandée n’est plus la mise à jour stable proposée.")
        with tempfile.TemporaryDirectory(prefix="audio-station-update-") as folder:
            directory = Path(folder)
            archive, project = directory / release.asset, directory / "source"
            _download(release, archive)
            _extract(archive, project, release)
            _write_status("installing", f"Installation de la version {version}.")
            subprocess.run(
                ["/usr/bin/bash", str(project / "deployment/install.sh"), *options],
                check=True, timeout=INSTALL_TIMEOUT, env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"},
            )
        _write_status("installed", f"Version {version} installée.")
    except (OSError, subprocess.SubprocessError, UpdateError) as error:
        if version == "restart":
            LOG.exception("Échec du redémarrage")
            detail = str(error) if isinstance(error, UpdateError) else "Le système a refusé le redémarrage."
            _write_status("restart_error", detail)
            raise SystemExit(1) from error
        LOG.exception("Échec de la mise à jour")
        detail = str(error) if isinstance(error, UpdateError) else "L’installation a échoué. Consultez le journal du Pi."
        _write_status("error", detail)
        raise SystemExit(1) from error


def main():
    parser = argparse.ArgumentParser(description="Téléchargement et mise à jour de MAP Station")
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--bootstrap", type=Path, metavar="DOSSIER")
    operation.add_argument("--install-request", action="store_true")
    args = parser.parse_args()
    if args.install_request:
        run_installer()
        return
    try:
        release = _find_release()
        path = args.bootstrap / release.asset
        _download(release, path)
        _extract(path, args.bootstrap / "source", release)
    except (OSError, UpdateError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
