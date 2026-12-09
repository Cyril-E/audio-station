"""Manage the local player and associated MAP Stations from one interface."""

import http.client
from ipaddress import ip_address
import json
import re
import secrets
import socket
import threading
from urllib.parse import urlsplit

from .discovery import local_address
from .player_api import AUTHORIZATION, DEVICE_ID, PLAYER_API_PATH, REMOTE_SOURCES
from .station import StationError, flag, integer, read_json, save_json, station_name


MULTI_STATION_PATH = "/api/multi-station"
MULTI_PLAYER_PATH = re.compile(rf"{MULTI_STATION_PATH}/(local|{DEVICE_ID.pattern})")
MAX_PEERS = 16
MAX_REPLY = 32 * 1024
TRANSPORT_COMMANDS = ("play", "pause", "stop", "previous", "next")
PLAYBACK_STATES = ("idle", "paused", "playing", "external")


def _private_host(address):
    return local_address(str(address)) and not (address.is_loopback or address.is_link_local
                                                or address.is_unspecified or address.is_multicast)


def station_origin(value):
    """Accept an origin, a bare host, or the player API address copied from Settings."""
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= 255:
        raise StationError("Indiquez l’adresse de la station.")
    value = value.strip()
    if any(char.isspace() or not char.isprintable() for char in value) or any(char in value for char in "\\?#%"):
        raise StationError("Adresse de station invalide.")
    has_scheme = "://" in value
    try:
        parts = urlsplit(value if has_scheme else f"http://{value}")
        host = parts.hostname
        port = parts.port if parts.port is not None else (80 if has_scheme else 8080)
    except ValueError as error:
        raise StationError("Adresse de station invalide.") from error
    if (parts.scheme != "http" or not host or parts.username is not None or not 1 <= port <= 65535
            or parts.path not in ("", "/", PLAYER_API_PATH, f"{PLAYER_API_PATH}/")):
        raise StationError("Indiquez l’adresse HTTP de la station sur le réseau local.")
    try:
        address = ip_address(host)
    except ValueError:
        host = host.removesuffix(".")
        if not host or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                           for label in host.split(".")):
            raise StationError("Nom réseau invalide.")
    else:
        address = getattr(address, "ipv4_mapped", None) or address
        if not _private_host(address):
            raise StationError("Choisissez une autre station sur le réseau local.")
        host = f"[{address}]" if address.version == 6 else str(address)
    return f"http://{host}:{port}"


def _resolve_station(host, port, *, family=socket.AF_UNSPEC):
    # Connect to the checked numeric address so a second lookup cannot change the destination.
    addresses = socket.getaddrinfo(host, port, family=family, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    for _, _, _, _, (ip, *_) in addresses:
        address = ip_address(ip)
        address = getattr(address, "ipv4_mapped", None) or address
        if _private_host(address):
            return str(address)
    raise StationError("L’adresse ne mène pas à une station du réseau local.", 422)


def _player_view(player):
    if (not isinstance(player, dict) or not isinstance(player.get("name"), str)
            or not player["name"].strip() or player.get("playback") not in PLAYBACK_STATES
            or not isinstance(player.get("controllable"), bool)):
        raise StationError("L’adresse ne répond pas comme une MAP Station.", 422)
    view = {key: player.get(key) for key in ("name", "playback", "source", "volume", "queueLength",
                                             "controllable", "syncAvailable", "receivingGroup")}
    if isinstance(view["source"], str) and view["source"] in REMOTE_SOURCES:
        view["playback"] = "external"
    track = player.get("current")
    view["current"] = ({key: track[key] for key in ("title", "artist", "liveTitle") if isinstance(track.get(key), str)}
                       if isinstance(track, dict) else None)
    return view


def station_request(origin, token, route="", data=None, *, address=None):
    target = urlsplit(origin)
    try:
        address = address or _resolve_station(target.hostname, target.port)
        connection = http.client.HTTPConnection(address, target.port, timeout=3)
        try:
            headers = {"Host": target.netloc, "Authorization": f"Bearer {token}", "Accept": "application/json"}
            if data is None:
                connection.request("GET", PLAYER_API_PATH + route, headers=headers)
            else:
                headers["Content-Type"] = "application/json"
                connection.request("POST", PLAYER_API_PATH + route, json.dumps(data), headers)
            with connection.getresponse() as response:
                if response.status in (401, 403):
                    raise StationError("Le jeton de lecture est refusé. Créez un jeton sur cette station.", 424)
                if response.status == 409 and data is not None:
                    raise StationError("Le lecteur de cette pièce n’accepte pas cette commande actuellement.", 409)
                if response.status == 503:
                    raise StationError("Le lecteur de cette pièce est indisponible.", 503)
                if response.status != 200 or response.headers.get_content_type() != "application/json":
                    raise StationError("L’adresse ne répond pas comme une MAP Station.", 422)
                payload = response.read(MAX_REPLY + 1)
        finally:
            connection.close()
    except (OSError, http.client.HTTPException) as error:
        raise StationError("La station est injoignable.", 502) from error
    if len(payload) > MAX_REPLY:
        raise StationError("La réponse de la station est trop volumineuse.", 422)
    try:
        player = json.loads(payload)
    except (ValueError, RecursionError) as error:
        raise StationError("La réponse de la station est invalide.", 422) from error
    return player



def _remote_player(origin, token, command=None):
    route = "/commands" if command is not None else ""
    return _player_view(station_request(origin, token, route, command))


class MultiStation:
    def __init__(self, player, state_dir, *, demo=False):
        self.player = player
        self.path = state_dir / "multi-station.json" if state_dir else None
        self.lock = threading.Lock()
        stored = read_json(self.path) if self.path else {}
        self.enabled = stored.get("enabled", demo)
        self.peers = stored.get("peers", {})

    def _save(self, enabled, peers):
        if self.path:
            save_json(self.path, {"enabled": enabled, "peers": peers})
        self.enabled = enabled
        self.peers = peers

    def _require_enabled(self):
        if not self.enabled:
            raise StationError("Activez l’interface multi-stations dans les réglages.", 409)

    def _list(self):
        return {"enabled": self.enabled, "stations": [
            {"id": "local", "name": self.player.station.preferences["name"], "origin": None},
            *({"id": key, "name": peer["name"], "origin": peer["origin"]} for key, peer in self.peers.items()),
        ]}

    def list(self):
        with self.lock:
            self._require_enabled()
            return self._list()

    def configure(self, data):
        action = data.get("action")
        if action == "enable":
            with self.lock:
                self._save(flag(data.get("enabled")), self.peers)
                return {"enabled": self.enabled}
        if action not in ("save", "remove"):
            raise StationError("Action multi-stations inconnue.")

        identifier = data.get("id")
        if identifier is not None and (not isinstance(identifier, str) or not DEVICE_ID.fullmatch(identifier)):
            raise StationError("Station invalide.")
        if action == "remove":
            with self.lock:
                self._require_enabled()
                peers = dict(self.peers)
                peers.pop(identifier, None)
                self._save(True, peers)
                return self._list()

        with self.lock:
            self._require_enabled()
            if identifier is not None and identifier not in self.peers:
                raise StationError("Cette station a été retirée.", 404)
        origin = station_origin(data.get("address"))
        token = data.get("token")
        if not isinstance(token, str) or not AUTHORIZATION.fullmatch(f"Bearer {token.strip()}"):
            raise StationError("Copiez le jeton créé dans les réglages de l’API de lecture de cette station.")
        token = token.strip()
        host = socket.gethostname().casefold()
        if urlsplit(origin).hostname in (host, f"{host}.local"):
            raise StationError("La station maître figure déjà dans la liste.", 409)
        name = station_name(_remote_player(origin, token)["name"], "Le nom de la station", limit=80)

        with self.lock:
            self._require_enabled()
            if identifier is not None and identifier not in self.peers:
                raise StationError("Cette station a été retirée.", 404)
            if any(peer["origin"] == origin and key != identifier for key, peer in self.peers.items()):
                raise StationError("Cette adresse figure déjà dans la liste.", 409)
            if identifier is None and len(self.peers) >= MAX_PEERS:
                raise StationError(f"Vous pouvez associer jusqu’à {MAX_PEERS} autres stations.", 409)
            peers = {**self.peers, (identifier or secrets.token_hex(12)): {"name": name, "origin": origin, "token": token}}
            self._save(True, peers)
            return self._list()

    def _peer(self, identifier):
        with self.lock:
            self._require_enabled()
            peer = self.peers.get(identifier)
            if identifier != "local" and peer is None:
                raise StationError("Cette station a été retirée.", 404)
            return peer

    def group_peers(self, identifiers):
        with self.lock:
            self._require_enabled()
            if any(key != "local" and key not in self.peers for key in identifiers):
                raise StationError("Une des stations sélectionnées a été retirée.", 404)
            return {key: self.peers.get(key) for key in identifiers}

    def status(self, identifier):
        peer = self._peer(identifier)
        if peer is None:
            return {"player": _player_view(self.player.status())}
        try:
            return {"player": _remote_player(peer["origin"], peer["token"])}
        except StationError as error:
            return {"state": {424: "pairing", 502: "offline"}.get(error.status, "unavailable"), "error": str(error)}

    def command(self, identifier, data):
        peer = self._peer(identifier)
        command = data.get("command")
        if command == "volume" and data.keys() == {"command", "value"}:
            integer(data["value"], 0, 100)
        elif command not in TRANSPORT_COMMANDS or data.keys() != {"command"}:
            raise StationError("Commande multi-stations invalide.")
        if peer is None:
            return {"player": _player_view(self.player.command(data))}
        return {"player": _remote_player(peer["origin"], peer["token"], data)}
