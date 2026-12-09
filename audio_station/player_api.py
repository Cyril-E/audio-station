"""Playback and per-device credentials for the versioned HTTP API."""

from hashlib import sha256
import hmac
import re
import secrets
import threading

from .station import StationError, read_json, save_json, station_name


PLAYER_API_PATH = "/api/v1/player"
DEVICE_ID = re.compile(r"[0-9a-f]{24}")
AUTHORIZATION = re.compile(r"(?i:Bearer) (as_([0-9a-f]{24})\.[A-Za-z0-9_-]{43})")
REMOTE_SOURCES = {"airplay", "bluetooth", "web", "ytcast", "sync"}
COMMANDS = {"play": "resume", "resume": "resume", "pause": "pause", "toggle": "toggle", "stop": "stop",
            "next": "next", "previous": "previous", "seek": "seek", "volume": "volume",
            "repeat": "repeat", "shuffle": "shuffle", "play-id": "play-id"}
VALUE_COMMANDS = {"seek", "volume", "repeat", "shuffle", "play-id"}


def _track(row):
    if not row:
        return None
    return {key: row[key] for key in ("id", "title", "artist", "album", "duration", "source", "liveTitle")
            if key in row}


class PlayerApi:
    def __init__(self, station, state_dir, version):
        self.station = station
        self.version = version
        self.path = state_dir / "player-api.json" if state_dir else None
        self.lock = threading.Lock()
        self.keys = read_json(self.path).get("keys", {}) if self.path else {}

    def _devices(self):
        return [{"id": identifier, "name": key["name"]} for identifier, key in self.keys.items()]

    def credentials(self):
        with self.lock:
            return {"available": self.path is not None, "devices": self._devices()}

    def configure(self, data):
        if not self.path:
            raise StationError("L’API de lecture est disponible sur le Pi.", 409)
        action = data.get("action")
        with self.lock:
            keys = dict(self.keys)
            new_key = {}
            if action == "create":
                name = station_name(data.get("name"), "Le nom du périphérique", limit=80)
                identifier = secrets.token_hex(12)
                token = f"as_{identifier}.{secrets.token_urlsafe(32)}"
                keys[identifier] = {"name": name, "digest": sha256(token.encode()).hexdigest()}
                new_key = {"token": token}
            elif action == "revoke":
                identifier = data.get("id")
                if not isinstance(identifier, str) or not DEVICE_ID.fullmatch(identifier):
                    raise StationError("Périphérique invalide.")
                keys.pop(identifier, None)
            else:
                raise StationError("Action inconnue pour l’API de lecture.")
            save_json(self.path, {"keys": keys})
            self.keys = keys
            return {"available": True, "devices": self._devices(), **new_key}

    def authorized(self, header):
        match = AUTHORIZATION.fullmatch(header or "")
        if not match:
            return False
        with self.lock:
            key = self.keys.get(match[2])
            return bool(key and hmac.compare_digest(key["digest"], sha256(match[1].encode()).hexdigest()))

    def _view(self, snapshot):
        current = _track(snapshot["current"])
        controllable = snapshot["mpdAvailable"] and snapshot["source"] not in REMOTE_SOURCES
        return {
            "version": self.version,
            **{key: snapshot[key] for key in ("name", "playback", "source", "volume", "repeat", "shuffle",
                                              "queueLength", "queueVersion")},
            "current": current,
            "elapsed": snapshot["elapsed"] if current else 0,
            "controllable": controllable,
            "syncAvailable": bool(snapshot.get("syncAvailable")),
            "receivingGroup": bool(snapshot.get("receivingGroup")),
            "canSeek": bool(controllable and snapshot["source"] != "radio" and current and current["duration"] > 0),
        }

    def status(self):
        return self._view(self.station.snapshot())

    def queue(self, offset, count):
        window = self.station.queue_window(offset, count)
        return {"offset": offset, "queueVersion": window["queueVersion"],
                "queue": [_track(row) for row in window["queue"]]}

    def command(self, data):
        command = data.get("command")
        if not isinstance(command, str) or command not in COMMANDS:
            raise StationError("Commande audio inconnue.")
        fields = {"command"}
        if command in VALUE_COMMANDS:
            fields.add("value")
        if command == "play-id":
            fields.add("queueVersion")
        if data.keys() != fields:
            raise StationError("Paramètres de commande invalides.")
        if command == "play-id" and (not isinstance(data["queueVersion"], str) or not data["queueVersion"]):
            raise StationError("Version de la file invalide.")

        with self.station.lock:
            before = self.status()
            if before["source"] in REMOTE_SOURCES:
                raise StationError("Cette source se pilote depuis l’appareil qui la diffuse.", 409)
            if not before["controllable"]:
                raise StationError("Le lecteur audio est indisponible.", 503)
            if command == "seek" and not before["canSeek"]:
                raise StationError("Le titre actuel ne permet pas de choisir une position de lecture.", 409)
            if command == "play-id" and data["queueVersion"] != before["queueVersion"]:
                raise StationError("La file a changé. Relisez-la avant de choisir un titre.", 409)
            self.station.player_action({"action": COMMANDS[command], "value": data.get("value")})
            return self.status()
