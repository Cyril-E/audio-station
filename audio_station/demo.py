"""Données et commandes de l’aperçu local."""
import threading
import time

from .station import PAGE, QUEUE_PAGE, StationError, flag, integer, queue_move, queue_move_position, seek_value, station_preferences


SAMPLES = [
    ("Après l’orage", "Les Heures Vertes", "Fenêtre ouverte", 252),
    ("Soleil bas", "Marée Douce", "Lignes de fuite", 227),
    ("La Traversée", "Studio Rivage", "Traversées", 296),
    ("Jardin d’hiver", "Les Heures Vertes", "Fenêtre ouverte", 203),
    ("Un dernier café", "Marée Douce", "Lignes de fuite", 241),
]
DEMO_OUTPUTS = {
    "default": "Sortie par défaut",
    "plughw:CARD=Headphones,DEV=0": "Prise jack intégrée",
    "plughw:CARD=HifiBerry,DEV=0": "Ampli HiFiBerry",
    "plughw:CARD=USB,DEV=0": "Carte audio USB",
    "plughw:CARD=HDMI,DEV=0": "HDMI",
}


class DemoStation:
    def __init__(self, name):
        self.lock = threading.RLock()
        self.preferences = {"name": name, "airplayName": name, "bluetoothName": name, "airplayEnabled": True}
        self.device = "default"
        self.tracks = [
            {"path": f"{album}/{title}.flac", "id": None, "title": title, "artist": artist,
             "album": album, "duration": duration, "source": "nas"}
            for title, artist, album, duration in SAMPLES
        ]
        self.queue = [dict(item, id=index) for index, item in enumerate(self.tracks, 1)]
        self.identifier = len(self.queue)
        self.queue_version = 0
        self.index = 0
        self.playback = "paused"
        self.position = 76.0
        self.clock = time.monotonic()
        self.volume = 38
        self.repeat = self.shuffle = False
        self.scan_until = 0
        self.bluetooth_active = False
        self.bluetooth_name = None
        self.pair_until = 0

    def _elapsed(self):
        return self.position + (time.monotonic() - self.clock if self.playback == "playing" else 0)

    def snapshot(self):
        with self.lock:
            current = self.queue[self.index] if self.queue else None
            if current and current["duration"] and self.playback == "playing" and self._elapsed() >= current["duration"]:
                self._skip(1)
                current = self.queue[self.index]
            return {
                **self.preferences,
                "demo": True,
                "device": DEMO_OUTPUTS[self.device], "musicDirectory": "/srv/audio-station/music",
                "mpdAvailable": True, "desktop": False,
                "airplayAvailable": self.preferences["airplayEnabled"] and not self.bluetooth_active,
                "airplayAdvertisedName": self.preferences["airplayName"] if not self.bluetooth_active else None,
                "airplayMode": "AirPlay", "external": None,
                "bluetooth": {"available": True, "active": self.bluetooth_active,
                              "pairing": time.monotonic() < self.pair_until,
                              "name": self.bluetooth_name if self.bluetooth_active else self.preferences["bluetoothName"],
                              "error": ""},
                "source": "bluetooth" if self.bluetooth_active else current and current["source"],
                "playback": "external" if self.bluetooth_active else self.playback,
                "current": None if self.bluetooth_active else current, "elapsed": self._elapsed(), "volume": self.volume,
                "repeat": self.repeat, "shuffle": self.shuffle, "queue": self.queue[:QUEUE_PAGE],
                "queueVersion": str(self.queue_version),
                "queueLength": len(self.queue), "indexing": time.monotonic() < self.scan_until,
                "libraryCount": len(self.tracks), "playerError": "",
            }

    def queue_window(self, offset, count):
        with self.lock:
            return {"queue": self.queue[offset:offset + count], "queueVersion": str(self.queue_version)}

    def library(self, path, query, offset):
        if query:
            tracks = [track for track in self.tracks if query.casefold() in
                      " ".join([track["title"], track["artist"], track["album"]]).casefold()]
        else:
            tracks = [track for track in self.tracks if track["album"] == path]
        folders = sorted({track["album"] for track in self.tracks}) if not (path or query) else []
        return {"directories": folders, "tracks": tracks[offset:offset + PAGE], "more": False}

    def artwork(self, song_id):
        return None

    def settings(self, data):
        with self.lock:
            self.preferences = station_preferences(data, self.preferences)

    def outputs(self):
        with self.lock:
            return {
                "available": True, "current": self.device, "error": "",
                "outputs": [{"id": device, "label": label} for device, label in DEMO_OUTPUTS.items()],
            }

    def select_output(self, data):
        device = data.get("device")
        with self.lock:
            if not isinstance(device, str) or device not in DEMO_OUTPUTS:
                raise StationError("Cette sortie audio n’est plus disponible.", 409)
            if device != self.device:
                if self.bluetooth_active:
                    raise StationError("Quittez le mode Bluetooth pour changer de sortie.", 409)
                if self.playback == "playing":
                    self.player_action({"action": "toggle"})
                self.device = device
            return self.outputs()

    def external_action(self, data):
        raise StationError("Le navigateur du Raspberry Pi est indisponible dans la démonstration.", 409)

    def bluetooth_action(self, data):
        with self.lock:
            action = data.get("action")
            match action:
                case "enable" | "pair":
                    if not self.bluetooth_active:
                        self.bluetooth_active = True
                        self.bluetooth_name = self.preferences["bluetoothName"]
                        self.position, self.playback = 0, "idle"
                    if action == "pair":
                        self.pair_until = time.monotonic() + 120
                case "disable":
                    self.bluetooth_active = False
                    self.pair_until = 0
                case _:
                    raise StationError("Commande Bluetooth inconnue.")

    def _start(self, index):
        self.index, self.position, self.clock = index, 0, time.monotonic()
        self.playback = "playing"

    def _skip(self, step):
        if self.queue:
            next_index = self.index + step
            if 0 <= next_index < len(self.queue) or self.repeat:
                self._start(next_index % len(self.queue))
            else:
                self.position = 0
                self.playback = "idle"

    def _append(self, item, immediate):
        self.identifier += 1
        self.queue_version += 1
        self.queue.append(dict(item, id=self.identifier))
        if immediate:
            self._start(len(self.queue) - 1)

    def play_episode(self, episode, immediate):
        with self.lock:
            if immediate and self.bluetooth_active:
                raise StationError("Quittez le mode Bluetooth pour reprendre le lecteur.", 409)
            self._append({"title": episode["title"], "artist": episode["artist"], "duration": episode["duration"],
                          "album": episode.get("album", ""), "path": None, "source": episode.get("source", "podcast"),
                          "_podcast_show": episode.get("_podcast_show"), "_podcast_episode": episode.get("_podcast_episode")},
                         immediate)

    def podcast_playback(self, previous_id):
        state = self.snapshot()
        if state["playback"] == "paused":
            return previous_id, None
        if state["playback"] != "playing" or not state["current"]:
            return None, None
        current = state["current"]
        return current["id"], current if current["id"] != previous_id else None

    def player_action(self, data):
        action, value = data.get("action"), data.get("value")
        with self.lock:
            if self.bluetooth_active and action in ("toggle", "pause", "resume", "next", "previous",
                                                       "seek", "play-id", "play-track"):
                raise StationError("Quittez le mode Bluetooth pour reprendre le lecteur.", 409)
            if action == "toggle":
                action = "pause" if self.playback == "playing" else "resume"
            if action == "pause" and self.playback == "playing":
                self.position, self.playback = self._elapsed(), "paused"
            elif action == "resume" and self.queue:
                self.position, self.clock = self._elapsed(), time.monotonic()
                self.playback = "playing"
            elif action == "stop":
                self.playback, self.position = "idle", 0
            elif action in ("next", "previous"):
                self._skip(1 if action == "next" else -1)
            elif action == "seek":
                self.position, self.clock = seek_value(value), time.monotonic()
            elif action == "volume":
                self.volume = integer(value, 0, 100)
            elif action in ("repeat", "shuffle"):
                setattr(self, action, flag(value))
            elif action in ("add-track", "play-track"):
                item = next((item for item in self.tracks if item["path"] == value), None)
                if not item:
                    raise StationError("Titre absent de la bibliothèque.", 404)
                self._append(item, action == "play-track")
            elif action in ("play-id", "remove-id"):
                index = next((index for index, item in enumerate(self.queue) if item["id"] == value), None)
                if index is None:
                    raise StationError("Titre absent de la file d’attente.", 404)
                if action == "play-id":
                    self._start(index)
                else:
                    self.queue.pop(index)
                    self.queue_version += 1
                    if index == self.index:
                        self.index = min(self.index, max(0, len(self.queue) - 1))
                        self.playback, self.position = "idle", 0
                    elif index < self.index:
                        self.index -= 1
            elif action == "move-id":
                identifier, anchor, after = queue_move(value)
                positions = {item["id"]: index for index, item in enumerate(self.queue)}
                if identifier not in positions or anchor not in positions:
                    raise StationError("La file a changé. Le titre à déplacer ou sa destination a disparu.", 409)
                current = self.queue[self.index]["id"]
                source = positions[identifier]
                destination = queue_move_position(source, positions[anchor], after)
                if source != destination:
                    self.queue.insert(destination, self.queue.pop(source))
                    self.index = next(index for index, item in enumerate(self.queue) if item["id"] == current)
                    self.queue_version += 1
            elif action == "clear":
                self.queue.clear()
                self.queue_version += 1
                self.index, self.position, self.playback = 0, 0, "idle"
            elif action == "update":
                self.scan_until = time.monotonic() + 1
