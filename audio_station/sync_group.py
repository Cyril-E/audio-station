"""Coordinate one group using the master's MPD player and the rooms' audio outputs."""

from concurrent.futures import ThreadPoolExecutor
from ipaddress import ip_address
import re
import secrets
import socket
import threading
import time
from urllib.parse import urlsplit

from .multi_station import MAX_PEERS, MULTI_STATION_PATH, _player_view, _private_host, _resolve_station, station_request
from .mpd import MpdError
from .player_api import DEVICE_ID, REMOTE_SOURCES
from .station import StationError, integer
from .sync_audio import SyncAudioError, receiver_key


GROUP_PATH = MULTI_STATION_PATH + "/group"
RECEIVER_ROUTE = "/sync"
STREAM_KEY = re.compile(r"[A-Za-z0-9_-]{32,128}")


def receiver_action(station, host, data):
    try:
        address = ip_address(host)
    except ValueError as error:
        raise StationError("Adresse privée IPv4 requise.", 403) from error
    if address.version != 4 or not _private_host(address):
        raise StationError("Adresse privée IPv4 requise.", 403)
    session = data.get("session")
    if not isinstance(session, str) or not DEVICE_ID.fullmatch(session):
        raise StationError("Identifiant de groupe invalide.")
    if not hasattr(station, "sync_audio"):
        raise StationError("Le récepteur n’est pas installé.", 503)
    action = data.get("action")
    if action == "join":
        client, key = data.get("client"), data.get("key")
        if (not isinstance(client, str) or not DEVICE_ID.fullmatch(client)
                or not isinstance(key, str) or not STREAM_KEY.fullmatch(key)):
            raise StationError("Paramètres de réception invalides.")
        station.join_sync(str(address), integer(data.get("port"), 1024, 65535), key, client, session)
        return {"running": True}
    if action in ("keep", "leave", "cancel"):
        return station.sync_lease(str(address), session, leave=action != "keep", rollback=action == "cancel")
    raise StationError("Commande de réception inconnue.")


def _route_to(origin):
    target = urlsplit(origin)
    address = _resolve_station(target.hostname, target.port, family=socket.AF_INET)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect((address, target.port))
        host = probe.getsockname()[0]
    if not _private_host(ip_address(host)):
        raise StationError("Le maître doit pouvoir joindre chaque pièce par le réseau privé.", 409)
    return address, host


class SyncGroup:
    def __init__(self, registry):
        self.registry = registry
        self.station = registry.player.station
        self.engine = getattr(self.station, "sync_audio", None)
        self.lock = threading.Lock()
        self.closed = threading.Event()
        self.rooms = {}
        self.session = None
        self.host = None
        self.error = ""
        self.worker = threading.Thread(target=self._maintain, daemon=True)
        self.worker.start()

    @property
    def available(self):
        return bool(self.engine and self.engine.can_host)

    def close(self):
        self.closed.set()
        with self.lock:
            if self.session:
                self._end()

    def configure_registry(self, data):
        with self.lock:
            if self.session:
                raise StationError("Terminez le groupe avant de modifier les stations associées.", 409)
            return self.registry.configure(data)

    def view(self):
        with self.lock:
            return self._view()

    def _view(self):
        active = self.session is not None
        rooms = []
        playback, track = "idle", None
        if active:
            player = self.registry.player.status()
            playback, track = player["playback"], player["current"]
            for identifier, room in self.rooms.items():
                rooms.append({"id": identifier, "name": room["name"], "volume": room["volume"],
                              "connected": self.engine.connected(room["client"])})
        else:
            for room in self.registry.list()["stations"]:
                local = room["id"] == "local"
                rooms.append({"id": room["id"], "name": room["name"], "volume": None,
                              "connected": bool(self.engine and self.station.sync_available) if local else None})
        return {"available": self.available, "active": active, "rooms": rooms,
                "playback": playback, "track": track, "error": self.error}

    def action(self, data):
        with self.lock:
            self.registry.list()
            action = data.get("action")
            if action == "start":
                if self.session:
                    raise StationError("Un groupe est déjà actif.", 409)
                if self.closed.is_set():
                    raise StationError("La station maître s’arrête.", 503)
                if not self.available:
                    raise StationError("Le moteur de lecture synchronisée est indisponible.", 503)
                self._start(data.get("ids"))
            elif not self.session:
                raise StationError("Sélectionnez d’abord les pièces d’un groupe.", 409)
            elif action == "stop":
                self._end()
            elif action in ("play", "pause"):
                self.registry.player.command({"command": action})
            elif action == "volume":
                identifier = data.get("id")
                room = self.rooms.get(identifier) if isinstance(identifier, str) else None
                if room is None:
                    raise StationError("Cette pièce ne fait pas partie du groupe.", 404)
                volume = integer(data.get("value"), 0, 100)
                try:
                    self.engine.set_volume(room["client"], volume)
                except SyncAudioError as error:
                    raise StationError(f"Le volume de {room['name']} est indisponible.", 503) from error
                room["volume"] = volume
            else:
                raise StationError("Commande de groupe inconnue.")
            return self._view()

    def _start(self, identifiers):
        if (not isinstance(identifiers, list) or not 2 <= len(identifiers) <= MAX_PEERS + 1
                or any(not isinstance(key, str) for key in identifiers) or len(set(identifiers)) != len(identifiers)):
            raise StationError("Sélectionnez au moins deux pièces différentes.")
        peers = self.registry.group_peers(identifiers)
        master = self.registry.player.status()
        if (not master["controllable"] or master["source"] in REMOTE_SOURCES
                or not master["queueLength"]):
            raise StationError("Choisissez une musique ou une radio dans le lecteur de la station maître.", 409)
        self.error = ""
        rooms = {}
        hosts = set()
        for identifier, peer in peers.items():
            address = None
            if peer:
                try:
                    address, host = _route_to(peer["origin"])
                    hosts.add(host)
                    player = _player_view(station_request(peer["origin"], peer["token"], address=address))
                    if not player.get("syncAvailable") or player.get("source") in REMOTE_SOURCES:
                        raise StationError("Récepteur indisponible.", 409)
                except (OSError, StationError) as error:
                    raise StationError(f"{peer['name']} ne peut pas rejoindre le groupe. Vérifiez sa sortie audio et sa version.", 409) from error
            else:
                player = master
                if not player["syncAvailable"]:
                    raise StationError("La sortie audio du maître est indisponible.", 409)
            volume = player.get("volume")
            rooms[identifier] = {"peer": peer, "address": address, "client": secrets.token_hex(12),
                                 "name": player["name"], "volume": volume if type(volume) is int and 0 <= volume <= 100 else 25}
        if len(hosts) != 1:
            raise StationError("Les pièces sélectionnées doivent être accessibles par la même interface réseau du maître.", 409)
        self.host = hosts.pop()
        self.rooms = rooms
        self.session = secrets.token_hex(12)
        try:
            port, key = self.engine.start_server(self.host)
            self.station.begin_sync_host()
            failures = self._send_to_rooms("join", port=port, key=key)
            if failures:
                raise StationError(f"Impossible d’associer {', '.join(failures)} au groupe. Vérifiez les sorties audio.", 409)
            deadline = time.monotonic() + 6
            waiting = list(rooms.values())
            while waiting and time.monotonic() < deadline:
                waiting = [room for room in waiting if not self.engine.connected(room["client"])]
                if waiting:
                    time.sleep(0.15)
            if waiting:
                raise StationError(f"Connexion audio indisponible pour {', '.join(room['name'] for room in waiting)}.", 503)
            for room in rooms.values():
                self.engine.set_volume(room["client"], room["volume"])
            self.registry.player.command({"command": "play"})
        except (StationError, SyncAudioError, OSError, MpdError) as error:
            self._end(rollback=True)
            if isinstance(error, StationError):
                raise
            raise StationError("Impossible de démarrer la lecture de groupe.", 503) from error

    def _send_to_rooms(self, action, *, port=None, key=None):
        def send(room):
            try:
                payload = {"action": action, "session": self.session}
                if action == "join":
                    payload.update(port=port, key=receiver_key(key, room["client"]), client=room["client"])
                if room["peer"]:
                    peer = room["peer"]
                    station_request(peer["origin"], peer["token"], RECEIVER_ROUTE, payload, address=room["address"])
                elif action == "join":
                    self.station.join_sync(self.host, port, payload["key"], room["client"], self.session, local=True)
                else:
                    self.station.sync_lease(self.host, self.session, leave=action != "keep", rollback=action == "cancel")
            except (OSError, MpdError, StationError, SyncAudioError):
                return room["name"]
            return None

        with ThreadPoolExecutor(max_workers=min(len(self.rooms), 8)) as pool:
            return [failure for failure in pool.map(send, self.rooms.values()) if failure]

    def _end(self, *, rollback=False):
        self._send_to_rooms("cancel" if rollback else "leave")
        self.station.end_sync_host(rollback=rollback)
        self.engine.stop_server()
        self.rooms = {}
        self.session = self.host = None

    def _maintain(self):
        while not self.closed.wait(8):
            with self.lock:
                if not self.session:
                    continue
                if not self.engine.server_running:
                    self._end()
                    self.error = "Le moteur de synchronisation s’est arrêté."
                    continue
                self._send_to_rooms("keep")
