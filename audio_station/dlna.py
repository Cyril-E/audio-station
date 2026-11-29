"""Discover and browse local UPnP AV ContentDirectory servers."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict, dataclass
import hashlib
import http.client
from ipaddress import IPv4Address, IPv4Network
import logging
from pathlib import Path
import re
import socket
import threading
import time
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
import xml.etree.ElementTree as ET

from .station import read_json, save_json


LOG = logging.getLogger(__name__)
SSDP = ("239.255.255.250", 1900)
DEVICE_TYPE = "urn:schemas-upnp-org:device:MediaServer:"
SERVICE_TYPE = "urn:schemas-upnp-org:service:ContentDirectory:"
SOAP = "http://schemas.xmlsoap.org/soap/envelope/"
PAGE_SIZE = 100
MAX_SERVERS = 24
MAX_XML = 2 * 1024 * 1024
MAX_FOLDER_TRACKS = 10_000
MAX_FOLDER_PAGES = 1_000
MAX_FOLDER_DEPTH = 32
FOLDER_TIMEOUT = 30
LAN_NETWORKS = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12",
                                       "192.168.0.0/16", "169.254.0.0/16")))


class DlnaError(ValueError):
    pass


def _local_peer(value):
    try:
        address = IPv4Address(value)
    except (TypeError, ValueError) as error:
        raise DlnaError("L’adresse du serveur DLNA est invalide.") from error
    if not any(address in network for network in LAN_NETWORKS):
        raise DlnaError("Le serveur DLNA doit être sur le réseau local.")
    return str(address)


def _split_url(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 4096
            or any(ord(char) < 32 or ord(char) == 127 or char == "\\" for char in value)):
        raise DlnaError("Adresse DLNA invalide.")
    try:
        parsed = urlsplit(value)
        port = parsed.port or 80
    except ValueError as error:
        raise DlnaError("Adresse DLNA invalide.") from error
    if (parsed.scheme != "http" or parsed.username is not None or parsed.port == 0
            or not parsed.hostname
            or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,252}", parsed.hostname)):
        raise DlnaError("Le serveur DLNA doit fournir une adresse HTTP locale.")
    return parsed, port


def _peer_url(value, peer, alias=None):
    parsed, port = _split_url(value)
    if parsed.hostname not in (peer, alias):
        raise DlnaError("L’adresse DLNA doit appartenir au serveur découvert.")
    # Pin network requests to the IPv4 address that replied to the SSDP search.
    authority = peer if port == 80 else f"{peer}:{port}"
    path = quote(parsed.path or "/", safe="/:@!$&'()*+,;=-._~%")
    query = quote(parsed.query, safe="/?:@!$&'()*+,;=-._~%")
    return urlunsplit(("http", authority, path, query, ""))


def _peer_link(base, value, peer, alias=None):
    try:
        location = urljoin(base, value)
    except ValueError as error:
        raise DlnaError("Adresse DLNA invalide.") from error
    return _peer_url(location, peer, alias)


@contextmanager
def _open(url, peer, body=None, headers=None, redirects=False):
    peer = _local_peer(peer)
    url = _peer_url(url, peer)
    request_headers = {"User-Agent": "Audio Station", "Accept-Encoding": "identity", **(headers or {})}
    for _ in range(4 if redirects else 1):
        parsed, port = _split_url(url)
        target = urlunsplit(("", "", parsed.path, parsed.query, ""))
        connection = http.client.HTTPConnection(peer, port, timeout=3)
        try:
            try:
                connection.request("POST" if body is not None else "GET", target, body, request_headers)
                response = connection.getresponse()
            except (OSError, http.client.HTTPException) as error:
                raise DlnaError("Le serveur DLNA ne répond pas.") from error
            with response:
                if redirects and response.status in (301, 302, 303, 307, 308) and response.getheader("Location"):
                    url = _peer_link(url, response.getheader("Location"), peer)
                    continue
                yield url, response
                return
        finally:
            connection.close()
    raise DlnaError("Le serveur DLNA redirige trop de fois.")


def open_media(entry, byte_range=None):
    """Open a DLNA audio URI previously resolved by track(), including after a restart."""
    if byte_range and not re.fullmatch(r"bytes=(?:\d+-\d*|-\d+)", byte_range):
        raise DlnaError("Plage audio DLNA invalide.")
    headers = {"Range": byte_range} if byte_range else None
    return _open(entry.get("media"), entry.get("_peer"), headers=headers, redirects=True)


def _xml(data):
    raw = data.encode("utf-8") if isinstance(data, str) else data
    if len(raw) > MAX_XML or re.search(br"<\s*!\s*(DOCTYPE|ENTITY)\b", raw.replace(b"\x00", b""), re.I):
        raise DlnaError("Le document XML du serveur DLNA est invalide.")
    try:
        return ET.fromstring(data)
    except (ET.ParseError, LookupError, ValueError) as error:
        raise DlnaError("Le serveur DLNA a renvoyé un document illisible.") from error


def _document(url, peer, body=None, headers=None):
    with _open(url, peer, body, headers) as (_, response):
        try:
            data = response.read(MAX_XML + 1)
        except (OSError, http.client.HTTPException) as error:
            raise DlnaError("La réponse du serveur DLNA a été interrompue.") from error
        if response.status != 200:
            if body and response.status == 500:
                raise DlnaError("Le serveur DLNA a refusé la navigation dans ce dossier ou titre.")
            raise DlnaError(f"Le serveur DLNA a répondu HTTP {response.status}.")
    return _xml(data)


def _tag(node):
    return node.tag.rsplit("}", 1)[-1].lower()


def _child(node, name):
    return next((child for child in node if _tag(child) == name.lower()), None)


def _text(node, name):
    child = _child(node, name)
    return (child.text or "").strip() if child is not None else ""


@dataclass(frozen=True)
class _Server:
    id: str
    name: str
    peer: str
    base: str
    alias: str
    control: str
    service: str

    def summary(self):
        return {"id": self.id, "name": self.name, "address": self.peer}


def _description(location, address):
    peer = _local_peer(address)
    advertised_host = _split_url(location)[0].hostname
    # A literal address in LOCATION must match the actual datagram sender.
    if re.fullmatch(r"[0-9.]+", advertised_host) and advertised_host != peer:
        raise DlnaError("Le serveur DLNA a annoncé une adresse différente de la sienne.")
    location = _peer_url(location, peer, advertised_host)
    root = _document(location, peer)
    base = _peer_link(location, _text(root, "URLBase") or location, peer, advertised_host)
    for device in root.iter():
        if _tag(device) != "device" or not _text(device, "deviceType").startswith(DEVICE_TYPE):
            continue
        services = _child(device, "serviceList")
        if services is None:
            continue
        for service in services:
            service_type = _text(service, "serviceType")
            control = _text(service, "controlURL")
            if not control or not re.fullmatch(re.escape(SERVICE_TYPE) + r"[1-9]\d{0,2}", service_type):
                continue
            endpoint = _peer_link(base, control, peer, advertised_host)
            udn = _text(device, "UDN").lower()
            identifier = hashlib.sha256((udn or endpoint).encode()).hexdigest()[:32]
            name = " ".join(_text(device, "friendlyName").split())[:120] or f"Serveur DLNA {peer}"
            return _Server(identifier, name, peer, base, advertised_host, endpoint, service_type)
    raise DlnaError("Cet appareil ne propose pas de bibliothèque DLNA.")


def _search_locations():
    locations = {}
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP) as udp:
            udp.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
            for target in (DEVICE_TYPE + "1", SERVICE_TYPE + "1"):
                packet = ('M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\n'
                          'MAN: "ssdp:discover"\r\nMX: 1\r\n' + f"ST: {target}\r\n\r\n").encode("ascii")
                udp.sendto(packet, SSDP)
            deadline = time.monotonic() + 1.5
            while (remaining := deadline - time.monotonic()) > 0 and len(locations) < MAX_SERVERS:
                udp.settimeout(remaining)
                try:
                    data, (peer, _) = udp.recvfrom(8192)
                except socket.timeout:
                    break
                lines = data.decode("latin-1").splitlines()
                if not lines or not re.match(r"HTTP/1\.[01] 200(?: |$)", lines[0], re.I):
                    continue
                for line in lines[1:]:
                    header, _, value = line.partition(":")
                    if header.strip().lower() == "location":
                        locations[(value.strip(), peer)] = None
                        break
    except OSError as error:
        raise DlnaError("La recherche de serveurs DLNA n’est pas disponible.") from error
    return locations


def _probe(target):
    try:
        return _description(*target)
    except DlnaError:
        return None


def _browse_request(server, object_id, offset=0, metadata=False):
    if not isinstance(object_id, str) or not 1 <= len(object_id) <= 2048 or not object_id.isprintable():
        raise DlnaError("Identifiant de dossier ou de titre DLNA invalide.")
    arguments = {"ObjectID": object_id, "BrowseFlag": "BrowseMetadata" if metadata else "BrowseDirectChildren",
                 "Filter": "*", "StartingIndex": str(offset), "RequestedCount": "1" if metadata else str(PAGE_SIZE),
                 "SortCriteria": ""}
    return _catalog_request(server, "Browse", arguments)


def _catalog_request(server, action, arguments):
    envelope = ET.Element("s:Envelope", {"xmlns:s": SOAP,
                                         "s:encodingStyle": "http://schemas.xmlsoap.org/soap/encoding/"})
    method = ET.SubElement(ET.SubElement(envelope, "s:Body"), f"u:{action}", {"xmlns:u": server.service})
    for name, value in arguments.items():
        ET.SubElement(method, name).text = value
    headers = {"Content-Type": 'text/xml; charset="utf-8"', "SOAPACTION": f'"{server.service}#{action}"'}
    root = _document(server.control, server.peer, ET.tostring(envelope, encoding="utf-8",
                                                             xml_declaration=True), headers)
    response = next((node for node in root.iter() if _tag(node) == f"{action.lower()}response"), None)
    if response is None or (result := _child(response, "Result")) is None:
        raise DlnaError("Le serveur DLNA n’a pas renvoyé de catalogue.")
    if len(result):
        didl = result[0]
    elif result.text and result.text.strip():
        didl = _xml(result.text.strip())
    else:
        didl = ET.Element("DIDL-Lite")
    if _tag(didl) != "didl-lite":
        raise DlnaError("Le catalogue fourni par le serveur DLNA n’est pas lisible.")
    return didl, _count(_text(response, "NumberReturned"), len(didl)), _count(_text(response, "TotalMatches"))


def _count(value, default=0):
    return int(value) if re.fullmatch(r"[0-9]{1,10}", value) else default


def _audio_duration(value):
    match = re.fullmatch(r"([0-9]{1,5}):([0-5][0-9]):([0-5][0-9](?:\.[0-9]{1,8})?)", value or "")
    return int(match[1]) * 3600 + int(match[2]) * 60 + float(match[3]) if match else 0


def _audio_item(item, server):
    audio_class = _text(item, "class").lower().startswith("object.item.audioitem")
    for resource in item:
        if _tag(resource) != "res" or not resource.text or not resource.text.strip():
            continue
        protocol = resource.get("protocolInfo", "").lower().split(":", 3)
        if len(protocol) == 4:
            transport, _, media_type, _ = protocol
            if transport != "http-get":
                continue
        else:
            media_type = ""
        if not (media_type.startswith("audio/") or audio_class and
                media_type in ("", "*", "application/octet-stream", "application/ogg")):
            continue
        try:
            media = _peer_link(server.base, resource.text.strip(), server.peer, server.alias)
        except DlnaError:
            continue
        album_artist = _text(item, "albumArtist") or next((
            (child.text or "").strip() for child in item
            if _tag(child) == "artist" and child.get("role", "").casefold() == "albumartist"
        ), "")
        return {
            "id": item.get("id", ""), "title": _text(item, "title")[:350] or "Titre DLNA",
            "artist": (_text(item, "artist") or _text(item, "creator"))[:350],
            "albumArtist": album_artist[:350],
            "album": _text(item, "album")[:350], "duration": _audio_duration(resource.get("duration")),
            "number": _count(_text(item, "originalTrackNumber")),
            "media": media, "_peer": server.peer,
        }
    return None


class DlnaLibraries:
    def __init__(self, state_dir):
        self.path = Path(state_dir) / "dlna-libraries.json" if state_dir is not None else None
        self._lock = threading.RLock()
        self._scan_lock = threading.Lock()
        self._scanned_at = float("-inf")
        self._discovered = {}
        self._saved = {}
        if self.path is not None:
            try:
                stored = read_json(self.path)
                self._saved = {key: _Server(**value) for key, value in stored.items()}
            except (OSError, ValueError, AttributeError, TypeError):
                LOG.warning("Impossible de relire les bibliothèques DLNA enregistrées.")

    @staticmethod
    def _summaries(items):
        return [server.summary() for server in sorted(items.values(), key=lambda server: server.name.casefold())]

    def list(self):
        with self._lock:
            return self._summaries(self._saved)

    def backup(self):
        with self._lock:
            return [asdict(server) for server in self._saved.values()]

    def prepare_restore(self, entries):
        if not isinstance(entries, list) or len(entries) > MAX_SERVERS:
            raise DlnaError("La sauvegarde contient trop de serveurs DLNA ou une liste invalide.")
        restored = {}
        for entry in entries:
            try:
                server = _Server(**entry)
                if (not re.fullmatch(r"[0-9a-f]{32}", server.id)
                        or not server.name.isprintable() or len(server.name) > 120
                        or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,252}", server.alias)
                        or not re.fullmatch(re.escape(SERVICE_TYPE) + r"[1-9]\d{0,2}", server.service)):
                    raise ValueError()
                peer = _local_peer(server.peer)
                if any(_peer_url(url, peer) != url for url in (server.base, server.control)):
                    raise ValueError()
            except (TypeError, ValueError, AttributeError) as error:
                raise DlnaError("La sauvegarde contient un serveur DLNA invalide.") from error
            restored[server.id] = server
        merged = {**self._saved, **restored}
        if len(merged) > MAX_SERVERS:
            raise DlnaError("La liste des serveurs DLNA serait pleine après restauration.")
        return merged

    def discover(self):
        with self._scan_lock:
            if time.monotonic() - self._scanned_at < 5:
                return self._summaries(self._discovered)
            with ThreadPoolExecutor(max_workers=8) as pool:
                servers = {server.id: server for server in pool.map(_probe, _search_locations()) if server}
            with self._lock:
                self._discovered = servers
                self._scanned_at = time.monotonic()
            return self._summaries(servers)

    def _store(self, sources):
        if self.path is not None:
            save_json(self.path, {key: asdict(value) for key, value in sources.items()})
        self._saved = sources
        return self._summaries(sources)

    def add(self, identifier):
        with self._lock:
            server = self._discovered.get(identifier) if isinstance(identifier, str) else None
            if not server or time.monotonic() - self._scanned_at > 300:
                raise DlnaError("Relancez la recherche avant d’ajouter ce serveur DLNA.")
            if len(self._saved) >= MAX_SERVERS and identifier not in self._saved:
                raise DlnaError("La liste des serveurs DLNA est pleine.")
            return self._store({**self._saved, identifier: server})

    def remove(self, identifier):
        with self._lock:
            if not isinstance(identifier, str) or identifier not in self._saved:
                raise DlnaError("Ce serveur DLNA n’est pas enregistré.")
            return self._store({key: server for key, server in self._saved.items() if key != identifier})

    def _server(self, identifier):
        with self._lock:
            server = self._saved.get(identifier) if isinstance(identifier, str) else None
        if server is None:
            raise DlnaError("Ce serveur DLNA n’est pas enregistré.")
        return server

    def browse(self, source_id, object_id="0", offset=0):
        if type(offset) is not int or not 0 <= offset <= 2**32 - 1:
            raise DlnaError("Position du catalogue DLNA invalide.")
        server = self._server(source_id)
        didl, returned, total = _browse_request(server, object_id, offset)
        directories, tracks = [], []
        for element in didl:
            identifier = element.get("id")
            if not identifier:
                continue
            if _tag(element) == "container":
                directories.append({"id": identifier, "name": _text(element, "title")[:350] or "Dossier"})
            elif _tag(element) == "item" and (audio := _audio_item(element, server)):
                tracks.append({key: audio[key] for key in ("id", "title", "artist", "album", "duration")})
        next_offset = offset + returned
        more = bool(returned and (next_offset < total if total else returned >= PAGE_SIZE))
        return {"name": server.name, "directories": directories, "tracks": tracks,
                "more": more, "nextOffset": next_offset}

    def folder_tracks(self, source_id, object_id="0"):
        """Collect playable tracks in the server's order, including subfolders."""
        server = self._server(source_id)
        tracks = []
        pages_left = MAX_FOLDER_PAGES
        deadline = time.monotonic() + FOLDER_TIMEOUT

        def visit(folder_id, ancestors):
            nonlocal pages_left
            if len(ancestors) >= MAX_FOLDER_DEPTH:
                raise DlnaError("Ce dossier DLNA contient trop de niveaux de sous-dossiers.")
            ancestors = (*ancestors, folder_id)
            offset = expected_total = 0
            while True:
                if not pages_left or time.monotonic() >= deadline:
                    raise DlnaError("Ce dossier DLNA est trop volumineux ou trop lent à parcourir. "
                                    "Choisissez un sous-dossier.")
                pages_left -= 1
                didl, returned, total = _browse_request(server, folder_id, offset)
                if returned != len(didl) or (total and expected_total and total != expected_total):
                    raise DlnaError("Le catalogue DLNA a changé ou a renvoyé une page incohérente.")
                # TotalMatches may be zero when the server cannot compute the total yet.
                expected_total = total or expected_total
                offset += returned
                if expected_total and (offset > expected_total or not returned):
                    raise DlnaError("Le serveur DLNA a renvoyé un dossier incomplet.")

                for element in didl:
                    identifier = element.get("id")
                    if not identifier:
                        continue
                    tag = _tag(element)
                    if tag == "container" and identifier not in ancestors:
                        visit(identifier, ancestors)
                    elif tag == "item" and (audio := _audio_item(element, server)):
                        if len(tracks) >= MAX_FOLDER_TRACKS:
                            raise DlnaError(f"Ce dossier DLNA contient plus de {MAX_FOLDER_TRACKS} titres.")
                        tracks.append(audio)

                if not returned or offset == expected_total:
                    return

        visit(object_id, ())
        return tracks

    def search(self, source_id, query, *, album=False, limit=120):
        server = self._server(source_id)
        needle = query.casefold()
        literal = '"' + query.replace("\\", "\\\\").replace('"', '\\"') + '"'
        criteria = (f"upnp:album = {literal}" if album else " or ".join(
            f"{tag} contains {literal}" for tag in ("dc:title", "upnp:artist", "upnp:album")))
        tracks = []
        seen = set()
        deadline = time.monotonic() + 8

        def collect(items):
            for item in items:
                if (_tag(item) != "item" or not item.get("id") or item.get("id") in seen
                        or not (track := _audio_item(item, server))):
                    continue
                fields = (track["album"], track["albumArtist"], track["artist"], track["title"])
                if ((album and fields[0].casefold() == needle)
                        or (not album and needle in " ".join(fields).casefold())):
                    seen.add(track["id"])
                    tracks.append(track)
                    if len(tracks) >= limit:
                        break

        try:
            offset = 0
            for _ in range(8):
                items, returned, total = _catalog_request(server, "Search", {
                    "ContainerID": "0", "SearchCriteria": criteria, "Filter": "*", "StartingIndex": str(offset),
                    "RequestedCount": str(PAGE_SIZE), "SortCriteria": "",
                })
                collect(items)
                offset += returned
                if len(tracks) >= limit or not returned or (total and offset >= total) or time.monotonic() >= deadline:
                    break
            if tracks:
                return tracks
        except DlnaError:
            pass

        # Some ContentDirectory servers provide Browse only. Prioritize music and matching folders.
        folders = deque([("0", 0)])
        visited = set()
        for _ in range(40):
            if not folders or time.monotonic() >= deadline or len(tracks) >= limit:
                break
            folder, offset = folders.popleft()
            if (folder, offset) in visited:
                continue
            visited.add((folder, offset))
            try:
                items, returned, total = _browse_request(server, folder, offset)
            except DlnaError:
                continue
            collect(items)
            if returned and (not total or offset + returned < total):
                folders.append((folder, offset + returned))
            for item in items:
                if _tag(item) == "container" and (identifier := item.get("id")):
                    name = _text(item, "title").casefold()
                    if needle in name or name in ("musique", "music", "albums", "artists", "artistes"):
                        folders.appendleft((identifier, 0))
                    else:
                        folders.append((identifier, 0))
        return tracks

    def track(self, source_id, object_id):
        server = self._server(source_id)
        didl, _, _ = _browse_request(server, object_id, metadata=True)
        for item in didl:
            if _tag(item) == "item" and item.get("id") == object_id and (audio := _audio_item(item, server)):
                return audio
        raise DlnaError("Ce titre DLNA n’est plus disponible en lecture audio.")
