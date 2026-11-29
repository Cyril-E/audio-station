"""Manage audio files deposited in the local MPD library."""

import contextlib
import errno
import os
from pathlib import Path
import re
import secrets
import stat
import threading
import time
import unicodedata

from .mpd import Mpd, MpdError


IMPORT_DIRECTORY = "audio-station-imports"
IMPORT_LABEL = "Fichiers déposés sur le Pi"
MAX_FILE_SIZE = 512 * 1024 * 1024
RESERVED_SPACE = 32 * 1024 * 1024
SCAN_INTERVAL = 3
FORMATS = frozenset({".aac", ".aif", ".aiff", ".alac", ".ape", ".dff", ".dsf", ".flac", ".m4a",
                     ".mp3", ".oga", ".ogg", ".opus", ".tta", ".wav", ".wma", ".wv"})
NETWORK_FILESYSTEMS = frozenset({"autofs", "cifs", "smb3", "nfs", "nfs4", "9p", "ceph", "fuse.glusterfs", "fuse.sshfs"})


class LocalMusicError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def filename(value):
    if (not isinstance(value, str) or not value.isprintable() or not value.strip()
            or "/" in value or "\\" in value or value.lstrip().startswith(".")):
        raise LocalMusicError("Le nom du fichier n’est pas valide.")
    value = unicodedata.normalize("NFC", value.strip())
    if len(value.encode()) > 240:
        raise LocalMusicError("Le nom du fichier est trop long.")
    if Path(value).suffix.lower() not in FORMATS:
        raise LocalMusicError("Ce format audio n’est pas pris en charge.", 415)
    return value


def is_local_storage(directory):
    try:
        mountinfo = Path("/proc/self/mountinfo").read_text().splitlines()
    except OSError:
        return True
    matches = []
    for line in mountinfo:
        location, _, filesystem = line.partition(" - ")
        mount = Path(re.sub(r"\\([0-7]{3})", lambda match: chr(int(match[1], 8)), location.split()[4]))
        if directory.is_relative_to(mount):
            matches.append((len(mount.parts), filesystem.split()[0]))
    return max(matches, default=(0, ""))[1] not in NETWORK_FILESYSTEMS


def _revision(info):
    return f"{info.st_dev:x}:{info.st_ino:x}:{info.st_ctime_ns:x}:{info.st_size:x}"


class LocalMusic:
    def __init__(self, directory):
        self.directory = directory / IMPORT_DIRECTORY
        self.local = is_local_storage(self.directory)
        if self.local:
            with contextlib.suppress(OSError):
                self.directory.mkdir(mode=0o700, exist_ok=True)
        self.transfer = threading.Lock()
        self.pending_index = threading.Event()
        self.next_index = 0
        self.next_scan = 0
        self.observed_files = None
        self.external_change = False
        if self.directory.is_dir() and not self.directory.is_symlink():
            self.pending_index.set()

    def available(self):
        return (self.local and not self.directory.is_symlink() and self.directory.is_dir()
                and os.access(self.directory, os.W_OK | os.X_OK))

    @contextlib.contextmanager
    def _open_directory(self):
        directory = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            yield directory
        finally:
            os.close(directory)

    def files(self, offset, count):
        if not is_local_storage(self.directory):
            raise LocalMusicError("Les fichiers déposés doivent être stockés sur le Pi.", 409)
        files = []
        try:
            with self._open_directory() as directory, os.scandir(directory) as entries:
                for entry in entries:
                    try:
                        filename(entry.name)
                        info = entry.stat(follow_symlinks=False)
                    except (FileNotFoundError, LocalMusicError):
                        continue
                    if stat.S_ISREG(info.st_mode):
                        files.append({"name": entry.name, "revision": _revision(info)})
        except OSError as error:
            raise LocalMusicError("Le dossier des fichiers déposés est indisponible.", 503) from error
        files.sort(key=lambda item: (item["name"].casefold(), item["name"]))
        return {"files": files[offset:offset + count], "more": len(files) > offset + count}

    def remove(self, name, revision):
        # Keep the exact name returned by the directory listing.
        filename(name)
        if not isinstance(revision, str) or not revision:
            raise LocalMusicError("Sélectionnez à nouveau le fichier à supprimer.")
        if not is_local_storage(self.directory):
            raise LocalMusicError("La suppression est réservée aux fichiers déposés sur le Pi.", 409)
        if not self.transfer.acquire(blocking=False):
            raise LocalMusicError("Un transfert est en cours sur le Pi. Réessayez dans un instant.", 409)
        try:
            with self._open_directory() as directory:
                try:
                    info = os.stat(name, dir_fd=directory, follow_symlinks=False)
                    if not stat.S_ISREG(info.st_mode) or _revision(info) != revision:
                        raise LocalMusicError("Le fichier a changé. Actualisez la liste avant de le supprimer.", 409)
                    os.unlink(name, dir_fd=directory)
                except FileNotFoundError:
                    pass
                self.pending_index.set()
        except OSError as error:
            raise LocalMusicError("Impossible de supprimer le fichier dans le dossier de dépôt.", 503) from error
        finally:
            self.transfer.release()

    def _observe_changes(self, now):
        if now < self.next_scan or not self.local:
            return
        self.next_scan = now + SCAN_INTERVAL
        if not self.available():
            return
        files = {}
        for root, directories, names in os.walk(self.directory):
            directories[:] = [name for name in directories if not name.startswith(".")]
            for name in names:
                if name.startswith(".") or Path(name).suffix.lower() not in FORMATS:
                    continue
                path = os.path.join(root, name)
                try:
                    info = os.stat(path, follow_symlinks=False)
                except OSError:
                    continue
                if stat.S_ISREG(info.st_mode):
                    files[path] = (info.st_ino, info.st_ctime_ns, info.st_size)
        if self.observed_files is not None:
            if files != self.observed_files:
                self.external_change = True
            elif self.external_change:
                self.pending_index.set()
                self.external_change = False
        self.observed_files = files

    def index(self, endpoint):
        now = time.monotonic()
        self._observe_changes(now)
        if not self.pending_index.is_set() or now < self.next_index:
            return
        self.pending_index.clear()
        try:
            with Mpd(endpoint) as mpd:
                mpd.command("update", IMPORT_DIRECTORY)
        except (MpdError, OSError):
            self.next_index = time.monotonic() + 3
            self.pending_index.set()

    def receive(self, source, name, length):
        name = filename(name)
        if not 0 < length <= MAX_FILE_SIZE:
            raise LocalMusicError("Le fichier doit contenir entre 1 octet et 512 Mio.", 413)
        if not is_local_storage(self.directory):
            raise LocalMusicError("Le dépôt de morceaux nécessite un dossier sur le Pi.", 409)
        if not self.transfer.acquire(blocking=False):
            raise LocalMusicError("Un autre dépôt est en cours sur le Pi. Réessayez dans un instant.", 409)
        try:
            with self._open_directory() as directory:
                self._write(directory, source, name, length)
        except FileExistsError as error:
            raise LocalMusicError("Un fichier de ce nom existe déjà dans les dépôts du Pi.", 409) from error
        except TimeoutError as error:
            raise LocalMusicError("Le délai de transfert est dépassé.", 408) from error
        except OSError as error:
            if error.errno in {errno.ENOSPC, errno.EDQUOT}:
                raise LocalMusicError("Il n’y a pas assez de place libre sur le Pi.", 507) from error
            if error.errno in {errno.EACCES, errno.ENOENT, errno.ENOTDIR, errno.ELOOP, errno.EROFS, errno.EPERM}:
                raise LocalMusicError("Le dossier de dépôt local n’est pas accessible en écriture.", 503) from error
            raise
        finally:
            self.transfer.release()
        self.pending_index.set()
        return name

    @staticmethod
    def _write(directory, source, name, length):
        space = os.fstatvfs(directory)
        if length + RESERVED_SPACE > space.f_bavail * space.f_frsize:
            raise LocalMusicError("Il n’y a pas assez de place libre sur le Pi.", 507)
        try:
            os.stat(name, dir_fd=directory, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError(name)

        temporary = f".audio-station-{secrets.token_hex(16)}.part"
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)
        try:
            with os.fdopen(fd, "wb") as target:
                remaining = length
                while remaining:
                    block = source.read(min(remaining, 128 * 1024))
                    if not block:
                        raise LocalMusicError("Le transfert du fichier est incomplet.")
                    target.write(block)
                    remaining -= len(block)
                target.flush()
                os.fsync(target.fileno())
            os.link(temporary, name, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
        finally:
            os.unlink(temporary, dir_fd=directory)
