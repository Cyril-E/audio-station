"""Private configuration and MPD mounts for SMB and NFS libraries."""

import logging
import re
import threading
from urllib.parse import quote, unquote, urlsplit, urlunsplit
from uuid import uuid4

from .mpd import Mpd, MpdError


LOG = logging.getLogger(__name__)
MOUNT_ID = re.compile(r"nas-[0-9a-f]{16}\Z")
SMB_USERINFO = re.compile(r"(smb://)[^/@\s\"<>]*@", re.IGNORECASE)


class NetworkLibraryError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def redact_storage_message(message):
    message = SMB_USERINFO.sub(r"\1", message)
    return re.sub(r'(mpd-mount-cache/)[^/"\r\n]+', r"\1[montage réseau]", message)


def normalize_address(value):
    if not isinstance(value, str) or not value.isprintable():
        raise NetworkLibraryError("Indiquez une adresse de partage SMB ou NFS.")
    address = value.strip()
    if address.startswith("\\\\"):
        address = "smb://" + address[2:].replace("\\", "/")
    elif address.startswith("//"):
        address = "smb:" + address
    elif "://" not in address:
        if match := re.fullmatch(r"([^/\s]+):(/.*)", address):
            address = f"nfs://{match[1]}{match[2]}"
        else:
            address = f"smb://{address}"
    try:
        parts = urlsplit(address)
        host = parts.hostname
        port = parts.port
    except ValueError as error:
        raise NetworkLibraryError("L’adresse du serveur est invalide.") from error
    if parts.scheme not in ("smb", "nfs") or not host:
        raise NetworkLibraryError("Utilisez une adresse smb:// ou nfs://.")
    if parts.username is not None:
        raise NetworkLibraryError("Saisissez les identifiants SMB dans les champs dédiés.")
    if port is not None or parts.fragment or "\\" in parts.path:
        raise NetworkLibraryError("L’adresse du partage contient un port ou un caractère non pris en charge.")
    try:
        if ":" in host:
            # urlsplit has already validated a bracketed IPv6 host.
            host = f"[{host}]"
        else:
            host = host.encode("idna").decode("ascii")
            if not re.fullmatch(r"[a-zA-Z0-9_.-]+", host):
                raise ValueError()
        segments = [unquote(segment, errors="strict") for segment in parts.path.strip("/").split("/")]
    except (UnicodeError, ValueError) as error:
        raise NetworkLibraryError("L’adresse du partage est invalide.") from error
    if segments == [""]:
        if parts.scheme == "smb":
            raise NetworkLibraryError("Indiquez le nom du partage SMB après le serveur.")
    elif any(not part.isprintable() or part in (".", "..") or "/" in part or "\\" in part for part in segments):
        raise NetworkLibraryError("Le chemin du partage est invalide.")
    if parts.query and (parts.scheme != "nfs" or parts.query not in ("version=3", "version=4")):
        raise NetworkLibraryError("Pour NFS, utilisez éventuellement ?version=3 ou ?version=4.")
    path = "/" + "/".join(quote(segment, safe="") for segment in segments)
    return urlunsplit((parts.scheme, host, path, parts.query, ""))


def _mount_url(address, username, password):
    if username:
        parts = urlsplit(address)
        auth = f"{quote(username, safe='')}:{quote(password, safe='')}"
        address = urlunsplit((parts.scheme, f"{auth}@{parts.netloc}", parts.path, parts.query, ""))
    # MPD uses the URI for the storage's database cache filename.
    if len(address.encode()) > 255:
        raise NetworkLibraryError("L’adresse et les identifiants sont trop longs pour le lecteur.")
    return address


def _credentials(data, address):
    username, password = data.get("username", ""), data.get("password", "")
    if not isinstance(username, str) or not isinstance(password, str):
        raise NetworkLibraryError("Les identifiants SMB sont invalides.")
    if (username and not username.isprintable()) or (password and not password.isprintable()):
        raise NetworkLibraryError("Les identifiants SMB contiennent un caractère interdit.")
    if (username or password) and not address.startswith("smb://"):
        raise NetworkLibraryError("Les identifiants sont réservés aux partages SMB.")
    if password and not username:
        raise NetworkLibraryError("Indiquez le compte associé au mot de passe SMB.")
    return username, password


class NetworkLibraries:
    def __init__(self, state_dir, endpoint, load, save):
        self.path = state_dir / "network-libraries.json"
        self.cache = state_dir / "mpd-mount-cache"
        self.cache.mkdir(mode=0o700, exist_ok=True)
        self.endpoint = endpoint
        self.save = save
        self.sources = load(self.path)
        self.status = {}
        self.reindex = set()
        self.lock = threading.RLock()
        self.wakeup = threading.Event()
        self.stop = threading.Event()
        self.worker = None

    def _wake_worker(self):
        if self.worker is None:
            self.worker = threading.Thread(target=self._run, name="network-libraries", daemon=True)
            self.worker.start()
        self.wakeup.set()

    def reconnect(self):
        with self.lock:
            self.status.clear()
            self.reindex.update(self.sources)
            self._wake_worker()

    def index_all(self):
        with self.lock:
            if self.sources:
                self.reindex.update(self.sources)
                self._wake_worker()

    def close(self):
        self.stop.set()
        self.wakeup.set()

    def directories(self):
        with self.lock:
            return {key: entry["name"] for key, entry in self.sources.items()}

    def public(self):
        with self.lock:
            return [{
                "id": key, "name": entry["name"], "address": entry["address"],
                "status": self.status.get(key, ("pending", ""))[0],
                "error": self.status.get(key, ("pending", ""))[1],
            } for key, entry in self.sources.items()]

    def backup(self):
        with self.lock:
            return [{"name": entry["name"], "address": entry["address"],
                     "protected": bool(entry.get("username"))} for entry in self.sources.values()]

    def prepare_restore(self, entries, parse_name):
        if not isinstance(entries, list) or len(entries) > 128:
            raise NetworkLibraryError("La liste des partages dans la sauvegarde est invalide.")
        merged = {**self.sources}
        by_address = {entry["address"]: key for key, entry in merged.items()}
        skipped = []
        for entry in entries:
            if not isinstance(entry, dict) or type(entry.get("protected")) is not bool:
                raise NetworkLibraryError("La sauvegarde contient un partage invalide.")
            name = parse_name(entry.get("name"), "Le nom du partage")
            address = normalize_address(entry.get("address"))
            if address in by_address:
                key = by_address[address]
                merged[key] = {**merged[key], "name": name}
            elif entry["protected"]:
                skipped.append(name)
            else:
                _mount_url(address, "", "")
                key = f"nas-{uuid4().hex[:16]}"
                merged[key] = {"name": name, "address": address, "username": "", "password": ""}
                by_address[address] = key
        return merged, skipped

    def action(self, data, parse_name):
        action = data.get("action")
        with self.lock:
            if action == "add":
                name = parse_name(data.get("name"), "Le nom du partage")
                address = normalize_address(data.get("address"))
                username, password = _credentials(data, address)
                _mount_url(address, username, password)
                if any(item["address"] == address for item in self.sources.values()):
                    raise NetworkLibraryError("Ce partage est déjà ajouté.", 409)
                identifier = f"nas-{uuid4().hex[:16]}"
                updated = {
                    **self.sources,
                    identifier: {"name": name, "address": address, "username": username, "password": password},
                }
                self.save(self.path, updated)
                self.sources = updated
            elif action in ("remove", "retry"):
                identifier = data.get("id")
                if not isinstance(identifier, str) or identifier not in self.sources:
                    raise NetworkLibraryError("Ce partage n’est plus enregistré.", 404)
                if action == "remove":
                    updated = {key: entry for key, entry in self.sources.items() if key != identifier}
                    self.save(self.path, updated)
                    self.sources = updated
                    self.reindex.discard(identifier)
                else:
                    self.reindex.add(identifier)
                self.status.pop(identifier, None)
            else:
                raise NetworkLibraryError("Commande inconnue pour les bibliothèques réseau.")
            self._wake_worker()
            return self.public()

    def _run(self):
        while not self.stop.is_set():
            self.wakeup.wait()
            self.wakeup.clear()
            if self.stop.is_set():
                return
            # MPD creates the command socket after starting its database.
            for _ in range(12):
                try:
                    with Mpd(self.endpoint) as mpd:
                        self._sync(mpd)
                    break
                except OSError:
                    if self.stop.wait(0.5):
                        return
                except MpdError:
                    self._mark_unavailable()
                    break
            else:
                self._mark_unavailable()

    def _mark_unavailable(self):
        with self.lock:
            for key in self.sources:
                self.status[key] = ("error", "Le moteur audio n’a pas pu ouvrir les bibliothèques réseau.")

    def _sync(self, mpd):
        with self.lock:
            sources = dict(self.sources)
            reindex = set(self.reindex)
            self.reindex.clear()
        mounts = {value for field, value in mpd.command("listmounts") if field == "mount"}
        # Clean up a mount restored by MPD after an interrupted removal.
        for key in mounts - sources.keys():
            if MOUNT_ID.fullmatch(key):
                try:
                    mpd.command("unmount", key)
                except MpdError:
                    LOG.warning("Impossible de retirer un montage de bibliothèque réseau.")
        for key, entry in sources.items():
            result = ("ready", "")
            try:
                if key not in mounts:
                    address = _mount_url(entry["address"], entry["username"], entry["password"])
                    mpd.command("mount", key, address)
                if key in reindex or key not in mounts:
                    mpd.command("update", key)
            except MpdError:
                result = ("error", "MPD a refusé le montage ou l’indexation de ce partage.")
            with self.lock:
                if key in self.sources and key not in self.reindex:
                    self.status[key] = result
