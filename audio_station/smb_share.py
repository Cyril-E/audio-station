"""Manage the authenticated Samba share for files stored on this Pi."""

import contextlib
import json
import logging
import os
from pathlib import Path
import pwd
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import threading
import time

from .local_music import IMPORT_DIRECTORY, is_local_storage
from .updates import _installation


LOG = logging.getLogger(__name__)
SPOOL = Path("/var/spool/audio-station-smb")
REQUEST = SPOOL / "request.json"
PASSWORD = SPOOL / "password"
STATUS = Path("/var/lib/audio-station-smb/status.json")
UNIT = Path("/etc/systemd/system/audio-station-smb.path")
SMB_CONFIG = Path("/etc/samba/smb.conf")
SHARE_CONFIG = Path("/etc/samba/audio-station-imports.conf")
SHARE = "AudioStation"
ACCOUNT = "audio-station-smb"
JOB_TIMEOUT = 600
LOCK = threading.Lock()


class ShareError(ValueError):
    pass


def _replace(path, contents, *, mode=0o644, owner=None):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        try:
            file.write(contents)
            file.flush()
            os.fchmod(file.fileno(), mode)
            if owner is not None:
                os.fchown(file.fileno(), *owner)
            os.fsync(file.fileno())
            os.replace(file.name, path)
        finally:
            Path(file.name).unlink(missing_ok=True)


def _read_private(name, owner, *, limit):
    directory = os.open(SPOOL, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        if os.fstat(directory).st_uid != 0:
            raise ShareError("Le dossier de demandes du partage doit appartenir à root.")
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        with os.fdopen(fd, "rb") as file:
            info = os.fstat(file.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != owner
                    or info.st_mode & 0o077 or not 0 < info.st_size <= limit):
                raise ShareError("Les données du partage sont invalides.")
            return file.read(limit + 1)
    finally:
        os.close(directory)


def share_status(*, demo=False, local_upload=False):
    installation = _installation() if not demo else None
    available = bool(installation and installation[0] == os.geteuid() and UNIT.is_file()
                     and os.access(SPOOL, os.W_OK | os.X_OK))
    if not available:
        return {"available": False}
    try:
        status = json.loads(STATUS.read_bytes())
    except (OSError, ValueError):
        status = {}
    enabled = status.get("enabled", False)
    job = status.get("status", "idle")
    message = status.get("message", "")
    if job == "working" and time.time() - status.get("timestamp", 0) > JOB_TIMEOUT:
        job, message = "error", "La configuration du partage a été interrompue."
    if REQUEST.exists() and job != "working":
        job, message = "queued", "Configuration du partage en attente."
    return {"available": True, "enabled": enabled, "canEnable": local_upload, "status": job, "message": message,
            "share": SHARE, "username": ACCOUNT, "passwordReady": enabled and PASSWORD.is_file()}


def share_action(data, *, demo=False, local_upload=False):
    with LOCK:
        status = share_status(demo=demo, local_upload=local_upload)
        if not status["available"]:
            raise ShareError("Le partage réseau se configure sur une station installée sur le Pi.")
        if status["status"] in ("queued", "working"):
            raise ShareError("Le partage est déjà en cours de configuration.")
        action = data.get("action")
        if action == "password":
            if not status["passwordReady"]:
                raise ShareError("Générez un mot de passe pour l’afficher.")
            try:
                password = _read_private(PASSWORD.name, os.geteuid(), limit=32).decode("ascii")
            except (OSError, UnicodeError) as error:
                raise ShareError("Générez un mot de passe pour l’afficher.") from error
            if not re.fullmatch(r"[A-Za-z0-9_-]{32}", password):
                raise ShareError("Le mot de passe disponible est invalide. Générez-en un nouveau.")
            PASSWORD.unlink()
            return {**status, "passwordReady": False, "password": password}
        if action not in ("enable", "disable"):
            raise ShareError("Action inconnue pour le partage réseau.")
        if action == "enable" and not local_upload:
            raise ShareError("Le dossier des fichiers déposés doit être accessible sur le Pi.")
        _replace(REQUEST, json.dumps({"action": action}).encode("ascii"), mode=0o600)
        return {**status, "status": "queued", "message": "Configuration du partage en attente."}


def _run(*args, input_data=None, capture=False):
    return subprocess.run(args, input=input_data, capture_output=capture, check=True, timeout=40)


def _install_samba():
    if not all(shutil.which(command) for command in ("smbd", "testparm", "smbpasswd", "smbclient")):
        env = {**os.environ, "DEBIAN_FRONTEND": "noninteractive"}
        subprocess.run(["apt-get", "update"], env=env, timeout=180, check=True)
        subprocess.run(["apt-get", "install", "-y", "--no-install-recommends", "samba", "smbclient"],
                       env=env, timeout=360, check=True)


def _directory(user):
    music = Path(os.environ.get("AUDIO_STATION_MUSIC", "/srv/audio-station/music")).resolve()
    directory = music / IMPORT_DIRECTORY
    info = directory.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != user.pw_uid or not is_local_storage(directory)
            or not str(directory).isprintable() or "%" in str(directory)):
        raise ShareError("Le partage nécessite un dossier de dépôt local appartenant à Audio Station.")
    return directory


def _share_config(user, directory):
    if not re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_-]*\$?", user.pw_name):
        raise ShareError("Le compte local d’Audio Station n’est pas compatible avec Samba.")
    return f"""[{SHARE}]
    comment = Fichiers audio déposés sur le Pi
    path = {directory}
    valid users = {ACCOUNT}
    force user = {user.pw_name}
    guest ok = no
    read only = no
    server smb encrypt = required
    hosts allow = 127.0.0.1 ::1 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 fc00::/7 fe80::/10
    follow symlinks = no
    wide links = no
    create mask = 0600
    force create mode = 0600
    directory mask = 0700
    force directory mode = 0700
    veto files = /.audio-station-*/
""".encode()


def _configured():
    return SHARE_CONFIG.is_file() and SHARE_CONFIG.stat().st_size > 0


def _apply_config(section):
    base = SMB_CONFIG.resolve(strict=True)
    info = base.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise ShareError("Le fichier de configuration Samba doit être réservé à l’administrateur du Pi.")
    mode = stat.S_IMODE(info.st_mode)
    owner = (info.st_uid, info.st_gid)
    original = base.read_bytes()
    previous = SHARE_CONFIG.read_bytes() if SHARE_CONFIG.is_file() else None
    include = f"    include = {SHARE_CONFIG}".encode()
    add_include = section and include.strip() not in {line.strip() for line in original.splitlines()}
    if add_include:
        config = _run("testparm", "-s", str(SMB_CONFIG), capture=True).stdout
        if re.search(rb"^\[audiostation\]\s*$", config, re.MULTILINE | re.IGNORECASE):
            raise ShareError("Un partage Samba nommé AudioStation existe déjà sur ce Pi.")
    try:
        _replace(SHARE_CONFIG, section)
        if add_include:
            _replace(base, original.rstrip() + b"\n\n[global]\n" + include + b"\n", mode=mode, owner=owner)
        _run("testparm", "-s", str(SMB_CONFIG), capture=True)
        if section:
            _run("systemctl", "enable", "--now", "smbd.service")
        _run("systemctl", "reload", "smbd.service")
    except (OSError, subprocess.SubprocessError):
        if add_include:
            _replace(base, original, mode=mode, owner=owner)
        if previous is None:
            SHARE_CONFIG.unlink(missing_ok=True)
        else:
            _replace(SHARE_CONFIG, previous)
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            _run("systemctl", "reload", "smbd.service")
        raise


def _enable(user):
    directory = _directory(user)
    section = _share_config(user, directory)
    _install_samba()
    try:
        account = pwd.getpwnam(ACCOUNT)
    except KeyError:
        _run("useradd", "--system", "--home-dir", "/nonexistent", "--shell", "/usr/sbin/nologin", ACCOUNT)
    else:
        if account.pw_dir != "/nonexistent" or account.pw_shell != "/usr/sbin/nologin":
            raise ShareError("Le compte réservé au partage SMB est déjà utilisé sur le Pi.")
    was_enabled = _configured()
    password = secrets.token_urlsafe(24)
    _run("smbpasswd", "-s", "-a", ACCOUNT, input_data=(password + "\n").encode() * 2, capture=True)
    _run("smbpasswd", "-e", ACCOUNT, capture=True)
    PASSWORD.unlink(missing_ok=True)
    _apply_config(section)
    try:
        if was_enabled:
            _run("smbcontrol", "smbd", "close-share", SHARE)
        with tempfile.NamedTemporaryFile() as auth, tempfile.NamedTemporaryFile() as probe:
            auth.write(f"username = {ACCOUNT}\npassword = {password}\n".encode("ascii"))
            auth.flush()
            probe.write(b"Audio Station SMB\n")
            probe.flush()
            target = directory / f".smb-check-{secrets.token_hex(12)}"
            try:
                _run("smbclient", f"//127.0.0.1/{SHARE}", "-A", auth.name,
                     "--client-protection=encrypt", "-c", f"put {probe.name} {target.name}", capture=True)
                info = target.lstat()
                if not stat.S_ISREG(info.st_mode) or info.st_uid != user.pw_uid or info.st_size != probe.tell():
                    raise ShareError("Le test de dépôt SMB a échoué dans le dossier audio.")
            finally:
                target.unlink(missing_ok=True)
    except (OSError, ShareError, subprocess.SubprocessError):
        if not was_enabled:
            _disable()
        raise
    _replace(PASSWORD, password.encode("ascii"), mode=0o600, owner=(user.pw_uid, -1))


def _disable():
    if _configured():
        _apply_config(b"")
        _run("smbcontrol", "smbd", "close-share", SHARE)
        _run("smbpasswd", "-d", ACCOUNT, capture=True)
    PASSWORD.unlink(missing_ok=True)


def _write_status(status, message):
    _replace(STATUS, json.dumps({"status": status, "enabled": _configured(), "message": message,
                                "timestamp": time.time()}).encode())


def apply_request():
    installation = _installation()
    if os.geteuid() != 0 or not installation:
        raise SystemExit("La configuration SMB demande une installation système d’Audio Station.")
    uid, _ = installation
    try:
        _write_status("working", "Configuration du partage SMB…")
        try:
            data = json.loads(_read_private(REQUEST.name, uid, limit=64))
        finally:
            REQUEST.unlink(missing_ok=True)
        action = data.get("action")
        if action == "enable":
            _enable(pwd.getpwuid(uid))
            message = "Partage SMB prêt. Affichez le mot de passe pour vous connecter."
        elif action == "disable":
            _disable()
            message = "Partage SMB désactivé."
        else:
            raise ShareError("Demande de partage SMB invalide.")
        _write_status("idle", message)
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError) as error:
        LOG.exception("Échec de la configuration du partage SMB")
        message = str(error) if isinstance(error, ShareError) else "La configuration SMB a échoué. Consultez le journal du Pi."
        _write_status("error", message)
        raise SystemExit(1) from error


if __name__ == "__main__":
    apply_request()
