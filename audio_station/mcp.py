"""Authenticated, stateless MCP tools for the station player."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import hmac
import json
import re
import secrets
import threading

from . import APP_NAME
from .dlna import DlnaError
from .mpd import MpdError
from .nas import redact_storage_message
from .station import StationError, flag, integer, read_json, save_json


MODERN_VERSION = "2026-07-28"
LEGACY_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
VERSIONS = (MODERN_VERSION, *LEGACY_VERSIONS)


def dlna_entry(source, track):
    key = sha256(f"dlna\0{source}\0{track['id']}".encode()).hexdigest()[:32]
    return dict(track, key=key, source="dlna")


def _tool(name, description, properties=None, required=(), read_only=False):
    return {
        "name": name, "description": description,
        "inputSchema": {"type": "object", "properties": properties or {},
                        "required": list(required), "additionalProperties": False},
        "annotations": {"readOnlyHint": read_only, "destructiveHint": False,
                        "idempotentHint": read_only, "openWorldHint": not read_only},
    }


_SEARCH_TEXT = {"type": "string", "minLength": 1, "maxLength": 350}
_SOURCE = {"type": "string", "description": "ID de la bibliothèque retourné par libraries, ou local pour la bibliothèque indexée."}
_IMMEDIATE = {"type": "boolean", "default": True, "description": "Lancer immédiatement. false ajoute en fin de file."}
_COMMANDS = ("pause", "resume", "stop", "previous", "next", "volume")
TOOLS = [
    _tool("station_status", "Nom de la pièce, lecture actuelle, volume et file d’attente.", read_only=True),
    _tool("libraries", "Bibliothèques musicales du Pi, des montages réseau et du DLNA.", read_only=True),
    _tool("search_music", "Cherche un titre, artiste ou album. Retourne les albums, titres et identifiants de lecture.",
          {"query": {**_SEARCH_TEXT, "maxLength": 120}, "source": _SOURCE}, ("query",), read_only=True),
    _tool("play_album", "Joue l’album indiqué par search_music dans l’ordre des pistes sur cette station.",
          {"album": _SEARCH_TEXT, "artist": _SEARCH_TEXT, "source": _SOURCE, "immediate": _IMMEDIATE},
          ("album", "source")),
    _tool("play_track", "Joue un titre retourné par search_music en passant ses champs source et id.",
          {"source": _SOURCE, "id": {"type": "string", "maxLength": 4096}, "immediate": _IMMEDIATE},
          ("source", "id")),
    _tool("control_playback", "Pilote la lecture de la station. Pour volume, indiquez une valeur entière de 0 à 100.",
          {"command": {"type": "string", "enum": list(_COMMANDS)},
           "value": {"type": "integer", "minimum": 0, "maximum": 100}}, ("command",)),
]
SCHEMAS = {tool["name"]: tool["inputSchema"] for tool in TOOLS}


def _text(value, maximum=350):
    if not isinstance(value, str) or not value.strip() or not value.isprintable() or len(value) > maximum:
        raise StationError("Valeur texte invalide.")
    return value.strip()


def _error(identifier, code, message):
    return {"jsonrpc": "2.0", "id": identifier, "error": {"code": code, "message": message}}


class Mcp:
    def __init__(self, station, dlna, state_dir, version):
        self.station = station
        self.dlna = dlna
        self.version = version
        self.path = state_dir / "mcp.json" if state_dir else None
        self.lock = threading.Lock()
        self.digest = read_json(self.path).get("digest", "") if self.path else ""

    def status(self):
        with self.lock:
            return {"available": self.path is not None, "enabled": bool(self.digest)}

    def configure(self, action):
        if not self.path:
            raise StationError("Le serveur MCP est disponible sur le Pi.", 409)
        if action not in ("rotate", "disable"):
            raise StationError("Commande MCP inconnue.")
        token = secrets.token_urlsafe(32) if action == "rotate" else ""
        digest = sha256(token.encode()).hexdigest() if token else ""
        with self.lock:
            save_json(self.path, {"digest": digest})
            self.digest = digest
        return {"available": True, "enabled": bool(token), **({"token": token} if token else {})}

    def authorized(self, header):
        match = re.fullmatch(r"(?i:Bearer) ([A-Za-z0-9_-]{43})", header or "")
        with self.lock:
            return bool(match and self.digest and hmac.compare_digest(
                self.digest, sha256(match[1].encode()).hexdigest(),
            ))

    def dispatch(self, data, headers):
        if (not isinstance(data, dict) or data.get("jsonrpc") != "2.0"
                or not isinstance(data.get("method"), str)
                or ("id" in data and (isinstance(data["id"], bool) or not isinstance(data["id"], (int, str))))):
            return 400, _error(None, -32600, "Requête JSON-RPC invalide.")
        identifier = data.get("id")
        method = data["method"]
        params = data.get("params", {})
        version = headers.get("MCP-Protocol-Version")
        modern = version == MODERN_VERSION
        if not isinstance(params, dict):
            return 400, _error(identifier, -32602, "Paramètres invalides.")
        if version and version not in VERSIONS:
            response = _error(identifier, -32022, "Version MCP non prise en charge.")
            response["error"]["data"] = {"supported": list(VERSIONS), "requested": version}
            return 400, response
        if modern:
            metadata = params.get("_meta", {})
            if (not isinstance(metadata, dict) or metadata.get("io.modelcontextprotocol/protocolVersion") != version
                    or headers.get("Mcp-Method") != method
                    or method == "tools/call" and headers.get("Mcp-Name") != params.get("name")):
                return 400, _error(identifier, -32020, "En-têtes MCP incompatibles avec la requête.")
        if identifier is None:
            return 202, None
        info = {"name": "audio-station", "title": APP_NAME, "version": self.version}
        instructions = "Utilisez station_status pour identifier la pièce et search_music pour résoudre les albums et titres."
        if modern and method == "server/discover":
            result = {"supportedVersions": list(VERSIONS), "capabilities": {"tools": {}},
                      "_meta": {"io.modelcontextprotocol/serverInfo": info}, "instructions": instructions}
        elif not modern and method == "initialize":
            requested = params.get("protocolVersion")
            result = {
                "protocolVersion": requested if requested in LEGACY_VERSIONS else LEGACY_VERSIONS[0],
                "capabilities": {"tools": {}}, "serverInfo": info, "instructions": instructions,
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            result = self._call(params)
        else:
            return 404 if modern else 200, _error(identifier, -32601, "Méthode inconnue.")
        if modern and method != "ping":
            result["resultType"] = "complete"
        return 200, {"jsonrpc": "2.0", "id": identifier, "result": result}

    def _call(self, params):
        name = params.get("name")
        arguments = params.get("arguments", {})
        schema = SCHEMAS.get(name) if isinstance(name, str) else None
        try:
            if (schema is None or not isinstance(arguments, dict)
                    or any(key not in schema["properties"] for key in arguments)
                    or any(key not in arguments for key in schema["required"])):
                raise StationError("Outil ou arguments invalides.")
            result = self._invoke(name, arguments)
            return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
                    "structuredContent": result}
        except (StationError, DlnaError, MpdError, OSError) as error:
            text = ("Le moteur audio est indisponible." if isinstance(error, OSError)
                    else redact_storage_message(str(error)))
            return {"content": [{"type": "text", "text": text}], "isError": True}

    def _library_sources(self):
        local = {"id": "local", "name": "Morceaux du Pi et partages indexés", "type": "indexed"}
        return [local, *[{"id": row["id"], "name": row["name"], "type": "dlna"} for row in self.dlna.list()]]

    def _search(self, query, source):
        sources = self._library_sources()
        if source:
            sources = [library for library in sources if library["id"] == source]
        if not sources:
            raise StationError("Bibliothèque inconnue.", 404)

        def search(library):
            key = library["id"]
            if key == "local":
                return key, self.station.library("", query, 0)["tracks"]
            return key, self.dlna.search(key, query)

        tracks, albums, unavailable = [], {}, []
        with ThreadPoolExecutor(max_workers=8) as pool:
            pending = [(library, pool.submit(search, library)) for library in sources]
            for library, future in pending:
                try:
                    key, results = future.result()
                except (MpdError, DlnaError, OSError, StationError):
                    unavailable.append(library["name"])
                    continue
                for row in results:
                    artist = row.get("albumArtist") or row.get("artist", "")
                    album = row.get("album", "")
                    tracks.append({"source": key, "id": row["path"] if key == "local" else row["id"],
                                   **{field: row[field] for field in ("title", "artist", "album", "duration")}})
                    if album:
                        record = {"source": key, "artist": artist, "album": album}
                        albums.setdefault((key, artist.casefold(), album.casefold()), record)
        return {"tracks": tracks[:30], "albums": list(albums.values())[:30], "unavailable": unavailable}

    def _play_album(self, args, immediate):
        album = _text(args["album"])
        artist = _text(args["artist"]) if "artist" in args else ""
        source = _text(args["source"], 64)
        if source == "local":
            paths = self.station.album_paths(album, artist)
            return self.station.play_album(paths, immediate)
        def matches_album(track):
            return (album.casefold() == track["album"].casefold() and
                    (not artist or artist.casefold() in {track["artist"].casefold(), track["albumArtist"].casefold()}))

        tracks = [track for track in self.dlna.search(source, album, album=True, limit=1001) if matches_album(track)]
        if not tracks and artist:
            # A Browse-only server may expose album tracks under the artist's folder.
            tracks = [track for track in self.dlna.search(source, artist, limit=1001) if matches_album(track)]
        unique = {}
        for track in tracks:
            unique.setdefault((track["media"], track["number"], track["title"].casefold()), track)
        if not unique:
            raise StationError("Aucun morceau trouvé pour cet album.", 404)
        if len(unique) > 1000:
            raise StationError("L’album contient trop de résultats. Précisez l’artiste.", 422)
        ordered = sorted(unique.values(), key=lambda track: track["number"] or 10**9)
        return self.station.play_folder([dlna_entry(source, track) for track in ordered], immediate)

    def _invoke(self, name, args):
        if name == "station_status":
            snapshot = self.station.snapshot()
            # No file paths, private share names or control/system settings in playback state.
            cleaned = [{key: row[key] for key in ("title", "artist", "album", "duration")}
                       for row in snapshot["queue"][:30]]
            current = snapshot["current"]
            return {**{key: snapshot[key] for key in ("name", "source", "playback", "elapsed", "volume", "queueLength")},
                    "current": {key: current[key] for key in ("title", "artist", "album", "duration", "liveTitle")
                                if key in current} if current else None,
                    "queue": cleaned}
        if name == "libraries":
            return {"libraries": self._library_sources()}
        if name == "search_music":
            return self._search(_text(args["query"], 120), _text(args["source"], 64) if "source" in args else None)
        if name == "control_playback":
            command = args["command"]
            if command not in _COMMANDS:
                raise StationError("Commande audio inconnue.")
            value = integer(args.get("value"), 0, 100) if command == "volume" else None
            self.station.player_action({"action": command, "value": value})
            return {"ok": True}
        immediate = flag(args.get("immediate", True))
        if name == "play_album":
            return {"added": self._play_album(args, immediate), "started": immediate}
        source = _text(args["source"], 64)
        identifier = args["id"]
        if not isinstance(identifier, str) or not identifier.isprintable() or not 1 <= len(identifier) <= 4096:
            raise StationError("Identifiant de morceau invalide.")
        if source == "local":
            self.station.player_action({"action": "play-track" if immediate else "add-track", "value": identifier})
        else:
            self.station.play_episode(dlna_entry(source, self.dlna.track(source, identifier)), immediate)
        return {"added": 1, "started": immediate}
