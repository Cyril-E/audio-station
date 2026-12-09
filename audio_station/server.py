import argparse
import contextlib
from html import escape
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
import json
import logging
import mimetypes
import os
from pathlib import Path
import re
import signal
import socketserver
import tempfile
import threading
from urllib.parse import parse_qs, urlsplit

from . import APP_NAME, backups, podcasts, radios
from .auth import Authentication, AuthError, COOKIE_NAME, USERNAME, session_cookie, session_token
from .demo import DemoStation
from .discovery import StationDiscovery, local_address
from .dlna import DlnaError, DlnaLibraries, open_media
from .mcp import Mcp, dlna_entry
from .local_music import LocalMusicError
from .matter_casting import MatterCasting
from .mpd import MpdError
from .multi_station import MULTI_PLAYER_PATH, MULTI_STATION_PATH, MultiStation
from .nas import NetworkLibraryError, redact_storage_message
from .player_api import PLAYER_API_PATH, PlayerApi
from .sharing import MAX_OFFER_SIZE, OFFER_PATH, SettingsSharing
from .smb_share import ShareError, share_action, share_status
from .sync_group import GROUP_PATH, RECEIVER_ROUTE, SyncGroup, receiver_action
from .station import QUEUE_LIMIT, QUEUE_PAGE, Station, StationError, flag, integer, read_json, save_json, station_name
from .updates import UpdateError, current_version, request_restart, request_update, restart_status, update_status


LOG = logging.getLogger(__name__)
WEB = Path(__file__).with_name("web").resolve()
STREAM_ID = re.compile(r"/stream/([a-f0-9]{32})")
RANGE = re.compile(r"bytes=(?:\d+-\d*|-\d+)")
MAX_BODY = 12 * 1024
EMBED_PATH = "/embed/stations/"
EMBED_COOKIE = "audio_station_embed_session"
EMBED_TEMPLATE = "embed-stations.html"
EMBED_ASSETS = {
    "style.css", "icons.js", "multi-station.js", "embed-stations.js", "favicon.png",
    "assets/dm-sans.woff2",
}
STATION_FRAGMENTS = ("stations-section", "stations-components")
EMBED_READ = {"/api/auth/session", "/api/stations", MULTI_STATION_PATH, GROUP_PATH}
EMBED_WRITE = {
    "/api/auth/login", "/api/auth/logout", "/api/auth/remember", MULTI_STATION_PATH, GROUP_PATH,
}


class HookHandler(socketserver.StreamRequestHandler):
    def handle(self):
        self.request.settimeout(6)
        try:
            raw = self.rfile.readline(60)
            generation, event = raw.decode("ascii").strip().split()
            self.server.station.airplay_event(int(generation), event)
            self.wfile.write(b"1")
        except (OSError, ValueError):
            LOG.debug("Événement AirPlay incomplet")


class Hooks(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, station, auth):
        self.demo = isinstance(station, DemoStation)
        self.state_dir = None if self.demo else station.state_dir
        self.matter_casting = MatterCasting(self.state_dir)
        super().__init__(address, Request)
        self.station = station
        self.auth = auth
        self.dlna = None if self.demo else DlnaLibraries(self.state_dir)
        self.version = current_version()
        self.discovery = StationDiscovery(self.state_dir)
        self.sharing = (SettingsSharing(station, self.dlna, self.discovery)
                        if not self.demo and find_spec("cryptography") else None)
        self.mcp = Mcp(station, self.dlna, self.state_dir, self.version)
        self.player_api = PlayerApi(station, self.state_dir, self.version)
        self.multi_station = MultiStation(self.player_api, self.state_dir, demo=self.demo)
        self.sync_group = SyncGroup(self.multi_station)
        self.podcast_library = (podcasts.PodcastLibrary(None, read_json, save_json) if self.demo
                                else station.podcast_library)
        self.radios = radios.Radios(self.state_dir)

    def server_close(self):
        if hasattr(self, "sync_group"):
            self.sync_group.close()
        self.matter_casting.close()
        super().server_close()

    def announce(self):
        if self.server_address[0] not in ("127.0.0.1", "::1"):
            self.discovery.announce(self.station.preferences["name"], self.server_port, self.version,
                                    sharing=self.sharing is not None)


class Request(BaseHTTPRequestHandler):
    server_version = "AudioStation"

    def setup(self):
        self.request.settimeout(18)
        super().setup()

    def log_message(self, *_):
        pass

    def _headers(self, status, content_type, length=None, extra=None, *, frameable=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        ancestor = "'self'" if frameable else "'none'"
        self.send_header("Content-Security-Policy", f"default-src 'self'; frame-ancestors {ancestor}; "
                         "object-src 'none'; base-uri 'none'; form-action 'self'; "
                         "style-src 'self' 'unsafe-inline'")
        self.send_header("Cache-Control", "no-cache" if content_type.startswith(("text/html", "text/css",
                         "text/javascript", "font/", "image/")) else "no-store")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()

    def _send(self, status, value, content_type="application/json; charset=utf-8", extra=None, *, frameable=False):
        self._headers(status, content_type, len(value), extra, frameable=frameable)
        if self.command != "HEAD":
            self.wfile.write(value)

    def _json(self, value, status=200, extra=None):
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
        self._send(status, encoded, extra=extra)

    def _token(self):
        return session_token(self.headers.get("Cookie", ""), name=EMBED_COOKIE if self.embedded_api else COOKIE_NAME)

    def _auth_status(self, token=None):
        auth = self.server.auth
        if auth is None:
            status = {"authenticated": True, "passwordChangeRequired": False, "setupRequired": False,
                      "remember": False, "demo": True, "username": USERNAME}
        else:
            if token is None:
                token = self._token()
            status = auth.status(token)
        if status["authenticated"]:
            status["multiStation"] = self.server.multi_station.enabled
        return status

    def _state(self):
        return {**self.server.station.snapshot(), "version": self.server.version,
                "matterCasting": self.server.matter_casting.status(),
                "restart": restart_status(self.server.state_dir, demo=self.server.demo),
                "podcastRevision": self.server.podcast_library.revision}

    def _authorize(self):
        if not self._auth_status()["authenticated"]:
            raise AuthError("Connectez-vous à la station.", 401, "authentication_required")

    def _auth_action(self, path, data):
        auth = self.server.auth
        if auth is None:
            raise AuthError("Le compte n’est pas utilisé dans l’aperçu local.", 403, "auth_disabled")
        token = self._token()
        peer = self.client_address[0]
        if path == "/api/auth/setup":
            if not local_address(peer):
                raise AuthError("La création du compte est réservée au réseau local.", 403, "setup_local_only")
            token = auth.setup(data.get("username"), data.get("password"))
        elif path == "/api/auth/login":
            token = auth.login(data.get("username"), data.get("password"), peer)
        elif path == "/api/auth/account":
            token = auth.change_account(token, data.get("currentPassword"), peer,
                                        username=data.get("username"), password=data.get("newPassword"))
        elif path == "/api/auth/password":
            token = auth.change_password(token, data.get("currentPassword"), data.get("newPassword"), peer)
        elif path == "/api/auth/remember":
            token = auth.remember_session(token, data.get("enabled"))
        else:
            auth.logout(token)
            token = ""
        secure = urlsplit(self.headers.get("Origin", "")).scheme == "https"
        status = self._auth_status(token)
        scope = {"name": EMBED_COOKIE, "path": EMBED_PATH} if self.embedded_api else {}
        cookie = session_cookie(token, secure=secure, remember=status["remember"], **scope)
        self._json(status, extra={"Set-Cookie": cookie})

    def _stream(self, key):
        if self.client_address[0] != "127.0.0.1" or not isinstance(self.server.station, Station):
            self._json({"error": "Flux introuvable."}, 404)
            return
        entry = self.server.station.stream_entry(key)
        if not entry:
            self._json({"error": "Fichier audio introuvable."}, 404)
            return
        if entry.get("source") == "radio":
            self._live_radio(entry["media"], entry.get("alternates", ()))
            return
        byte_range = self.headers.get("Range")
        if byte_range and not RANGE.fullmatch(byte_range):
            self._json({"error": "Plage audio invalide."}, 416)
            return
        stream = (open_media(entry, byte_range) if entry.get("source") == "dlna"
                  else podcasts.open_public(entry["media"], byte_range))
        with stream as (_, audio):
            if audio.status not in (200, 206, 416):
                self._json({"error": "Le serveur ne fournit pas ce fichier audio."}, 502)
                return
            headers = {key: audio.getheader(key) for key in ("Content-Range", "Accept-Ranges")
                       if audio.getheader(key)}
            length = audio.getheader("Content-Length")
            content_type = audio.getheader("Content-Type") or "application/octet-stream"
            if content_type.startswith(("text/", "application/json", "image/", "video/")):
                self._json({"error": "Le lien ne fournit pas un fichier audio."}, 502)
                return
            self._headers(audio.status, content_type, length, headers)
            if self.command != "HEAD":
                try:
                    while block := audio.read(64 * 1024):
                        self.wfile.write(block)
                except (OSError, http.client.HTTPException):
                    self.close_connection = True

    def _live_radio(self, url, alternates):
        self.close_connection = True
        icy = self.headers.get("Icy-MetaData") == "1"
        with radios.open_first((url, *alternates), icy=icy) as (_, (content_type, audio, first_bytes)):
            interval = radios.icy_interval(audio)
            self._headers(200, content_type, extra={"icy-metaint": str(interval)} if interval else None)
            if self.command != "HEAD":
                with contextlib.suppress(OSError, http.client.HTTPException):
                    self.wfile.write(first_bytes)
                    while block := audio.read1(64 * 1024):
                        self.wfile.write(block)

    def _static(self, path, *, frameable=False):
        name = "/index.html" if path == "/" else path
        file = (WEB / name.lstrip("/")).resolve()
        if (not file.is_relative_to(WEB) or not file.is_file()
                or (file.name == EMBED_TEMPLATE and not frameable)):
            self._json({"error": "Page introuvable."}, 404)
            return
        mime = mimetypes.guess_type(str(file))[0] or "application/octet-stream"
        if mime.startswith("text/"):
            mime += "; charset=utf-8"
        content = file.read_bytes()
        if file == WEB / "index.html" or frameable:
            for fragment in STATION_FRAGMENTS:
                marker = f"<!-- {fragment} -->".encode()
                content = content.replace(marker, (WEB / f"{fragment}.html").read_bytes(), 1)
        if file == WEB / "index.html":
            name = escape(self.server.station.preferences["name"])
            content = content.replace(b"<title>MAP Station</title>", f"<title>{name}</title>".encode("utf-8"), 1)
        self._send(200, content, mime, frameable=frameable)

    def _embed(self, path, *, post):
        suffix = path.removeprefix(EMBED_PATH)
        if not post:
            if path == EMBED_PATH.rstrip("/"):
                self._send(308, b"", extra={"Location": EMBED_PATH})
                return
            if suffix == "":
                self._static(f"/{EMBED_TEMPLATE}", frameable=True)
                return
            if suffix == "open":
                self._send(302, b"", extra={"Location": "/"})
                return
            if suffix in EMBED_ASSETS:
                self._static(f"/{suffix}")
                return

        endpoint = f"/{suffix}"
        if endpoint not in (EMBED_WRITE if post else EMBED_READ) and not MULTI_PLAYER_PATH.fullmatch(endpoint):
            raise StationError("Adresse inconnue dans la vue intégrée.", 404)
        self.embedded_api = True
        if post:
            self._post(endpoint)
        else:
            self._get(endpoint)

    def _dispatch(self, *, post=False):
        self.embedded_api = False
        path = urlsplit(self.path).path
        if path == EMBED_PATH.rstrip("/") or path.startswith(EMBED_PATH):
            self._embed(path, post=post)
        elif post:
            self._post(self.path)
        else:
            self._get(self.path)

    def _upload_music(self, parsed):
        self.close_connection = True
        if self.server.demo:
            raise StationError("Le dépôt de morceaux est disponible sur le Pi.", 409)
        if self.headers.get_content_type() != "application/octet-stream" or self.headers.get("Transfer-Encoding"):
            raise StationError("Envoyez un fichier audio avec une taille connue.", 415)
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,12}", lengths[0]):
            raise StationError("La taille du fichier est requise.", 411)
        names = parse_qs(parsed.query, max_num_fields=2, keep_blank_values=True).get("name", [])
        if len(names) != 1:
            raise StationError("Le nom du fichier est requis.")
        name = self.server.station.local_music.receive(self.rfile, names[0], int(lengths[0]))
        self._json({"name": name}, 201)

    def _get(self, path):
        parsed = urlsplit(path)
        station = self.server.station
        if match := STREAM_ID.fullmatch(parsed.path):
            self._stream(match[1])
            return
        if parsed.path == "/mcp":
            self._mcp()
            return
        if parsed.path == PLAYER_API_PATH or parsed.path.startswith(f"{PLAYER_API_PATH}/"):
            self._player_api(parsed)
            return
        if not parsed.path.startswith("/api/"):
            self._static(parsed.path)
            return
        if parsed.path == "/api/auth/session":
            self._json(self._auth_status())
            return
        self._authorize()
        query = parse_qs(parsed.query, max_num_fields=12, keep_blank_values=parsed.path == "/api/radios/search")

        def param(key, default=""):
            return query.get(key, [default])[0]

        if parsed.path == "/api/state":
            self._json(self._state())
        elif parsed.path == "/api/player/spectrum":
            self._json({"levels": None} if self.server.demo else station.spectrum_frame())
        elif parsed.path == "/api/player/queue":
            offset = integer(int(param("offset", "0")), 0, QUEUE_LIMIT)
            count = integer(int(param("count", str(QUEUE_PAGE))), 1, QUEUE_LIMIT)
            self._json(station.queue_window(offset, count))
        elif parsed.path == "/api/outputs":
            self._json(station.outputs())
        elif parsed.path == "/api/bluetooth/devices":
            self._json({"devices": []} if self.server.demo else station.bluetooth_devices())
        elif parsed.path == "/api/update":
            self._json(update_status(self.server.state_dir, demo=self.server.demo))
        elif parsed.path == "/api/mcp":
            self._json(self.server.mcp.status())
        elif parsed.path == "/api/settings/player-api":
            self._json(self.server.player_api.credentials())
        elif parsed.path == "/api/settings/import-share":
            self._json(share_status(demo=self.server.demo,
                                    local_upload=not self.server.demo and station.local_music.available()))
        elif parsed.path == "/api/stations":
            self._json(self.server.discovery.scan())
        elif parsed.path == GROUP_PATH:
            self._json(self.server.sync_group.view())
        elif parsed.path == MULTI_STATION_PATH:
            self._json(self.server.multi_station.list())
        elif match := MULTI_PLAYER_PATH.fullmatch(parsed.path):
            self._json(self.server.multi_station.status(match[1]))
        elif parsed.path == "/api/settings/share":
            sharing = self.server.sharing
            self._json({"available": sharing is not None, **(sharing.status() if sharing else {"status": "idle"})})
        elif parsed.path == "/api/settings/backup":
            if self.server.demo:
                raise StationError("La sauvegarde est disponible sur le Pi.", 409)
            self._json(backups.create(station, self.server.dlna))
        elif parsed.path == "/api/library":
            offset = integer(int(param("offset", "0")), 0, 10**6)
            self._json(station.library(param("path"), param("q").strip()[:120], offset))
        elif parsed.path == "/api/library/imports":
            if self.server.demo:
                raise StationError("Les fichiers déposés sont accessibles sur le Pi.", 409)
            offset = integer(int(param("offset", "0")), 0, 10**6)
            self._json(station.local_music.files(offset, 100))
        elif parsed.path == "/api/network-libraries":
            self._json([] if self.server.demo else station.network_libraries())
        elif parsed.path == "/api/dlna":
            self._json(self.server.dlna.list() if self.server.dlna else [])
        elif parsed.path == "/api/dlna/browse":
            if self.server.dlna is None:
                raise StationError("Le serveur DLNA est disponible sur le Pi.", 409)
            offset = integer(int(param("offset", "0")), 0, 10**6)
            self._json(self.server.dlna.browse(param("source"), param("id", "0"), offset))
        elif parsed.path == "/api/podcasts/search":
            self._json(podcasts.search(param("q"), param("country", "FR").upper()))
        elif parsed.path == "/api/podcasts/favorites":
            self._json(self.server.podcast_library.overview(param("url")))
        elif parsed.path == "/api/radios":
            self._json(self.server.radios.favorites())
        elif parsed.path == "/api/radios/search":
            self._json(self.server.radios.search(param("q"), param("country", "FR")))
        elif parsed.path == "/api/podcasts/feed":
            self._json(self.server.podcast_library.browse(param("url")))
        elif art := re.fullmatch(r"/api/art/([0-9]{1,10})", parsed.path):
            image = station.artwork(int(art[1]))
            if image and image.startswith(b"\xff\xd8\xff"):
                self._send(200, image, "image/jpeg")
            elif image and image.startswith(b"\x89PNG\r\n\x1a\n"):
                self._send(200, image, "image/png")
            elif image and image.startswith(b"RIFF") and image[8:12] == b"WEBP":
                self._send(200, image, "image/webp")
            else:
                self._json({"error": "Pochette indisponible."}, 404)
        else:
            self._json({"error": "Adresse inconnue."}, 404)

    def _player_api(self, parsed):
        if not local_address(self.client_address[0]):
            raise StationError("L’API de lecture est réservée au réseau local.", 403)
        player = self.server.player_api
        if not player.authorized(self.headers.get("Authorization")):
            self._json({"error": "Jeton de l’API de lecture requis."}, 401,
                       {"WWW-Authenticate": f'Bearer realm="{APP_NAME} Player"'})
            return
        route = parsed.path.removeprefix(PLAYER_API_PATH)
        if route not in ("", "/queue", "/commands", RECEIVER_ROUTE):
            raise StationError("Adresse inconnue.", 404)
        methods = ("POST",) if route in ("/commands", RECEIVER_ROUTE) else ("GET", "HEAD")
        if self.command not in methods:
            self._json({"error": "Méthode non disponible pour cette adresse."}, 405, {"Allow": ", ".join(methods)})
            return
        if route == "":
            self._json(player.status())
            return
        if route == "/queue":
            query = parse_qs(parsed.query, keep_blank_values=True, max_num_fields=2)
            if any(key not in ("offset", "count") or len(values) != 1 or not values[0].isdecimal()
                   for key, values in query.items()):
                raise StationError("Paramètres de pagination invalides.")
            offset = integer(int(query.get("offset", ["0"])[0]), 0, QUEUE_LIMIT)
            count = integer(int(query.get("count", ["50"])[0]), 1, QUEUE_PAGE)
            self._json(player.queue(offset, count))
            return
        if self.headers.get_content_type() != "application/json":
            raise StationError("Envoyez une commande JSON.", 415)
        length = int(self.headers.get("Content-Length", 0))
        if not 0 < length <= 4096:
            raise StationError("Commande vide ou trop volumineuse.", 413)
        try:
            data = json.loads(self.rfile.read(length))
        except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
            raise StationError("Commande JSON invalide.") from error
        if not isinstance(data, dict):
            raise StationError("Commande JSON invalide.")
        if route == RECEIVER_ROUTE:
            self._json(receiver_action(self.server.station, self.client_address[0], data))
        else:
            self._json(player.command(data))

    def _mcp(self):
        if self.headers.get("Origin") is not None or not local_address(self.client_address[0]):
            self._json({"error": "Accès MCP réservé aux clients du réseau local."}, 403)
            return
        if not self.server.mcp.authorized(self.headers.get("Authorization")):
            self._json({"error": "Jeton MCP requis."}, 401, {"WWW-Authenticate": f'Bearer realm="{APP_NAME}"'})
            return
        if self.command != "POST":
            self._json({"error": "Ce serveur MCP répond aux requêtes POST."}, 405, {"Allow": "POST"})
            return
        if self.headers.get_content_type() != "application/json":
            self._json({"error": "Envoyez une requête MCP JSON."}, 415)
            return
        length = int(self.headers.get("Content-Length", 0))
        if not 0 < length <= MAX_BODY:
            self._json({"error": "Requête MCP vide ou trop volumineuse."}, 413)
            return
        try:
            data = json.loads(self.rfile.read(length))
        except (UnicodeError, json.JSONDecodeError, RecursionError):
            self._json({"jsonrpc": "2.0", "id": None,
                        "error": {"code": -32700, "message": "JSON invalide."}}, 400)
            return
        status, answer = self.server.mcp.dispatch(data, self.headers)
        if answer is None:
            self._send(status, b"")
        else:
            self._json(answer, status)

    def _settings_offer(self):
        sharing = self.server.sharing
        if not sharing:
            raise StationError("Réception de réglages indisponible.", 404)
        if self.headers.get("Origin") is not None or not local_address(self.client_address[0]):
            raise StationError("La réception est réservée aux stations du réseau local.", 403)
        if self.headers.get_content_type() != "application/json":
            raise StationError("Le transfert doit contenir du JSON.", 415)
        length = int(self.headers.get("Content-Length", 0))
        if not 0 < length <= MAX_OFFER_SIZE:
            raise StationError("Transfert vide ou trop volumineux.", 413)
        try:
            data = json.loads(self.rfile.read(length))
        except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
            raise StationError("Transfert illisible.") from error
        if not isinstance(data, dict):
            raise StationError("Transfert invalide.")
        self._json(sharing.offer(data))

    def _post(self, path):
        if path == "/mcp":
            self._mcp()
            return
        if path == OFFER_PATH:
            self._settings_offer()
            return
        parsed = urlsplit(path)
        if parsed.path == PLAYER_API_PATH or parsed.path.startswith(f"{PLAYER_API_PATH}/"):
            self._player_api(parsed)
            return
        origin = self.headers.get("Origin")
        host = self.headers.get("Host", "").lower()
        if (self.headers.get("X-Audio-Station") != "1"
                or self.headers.get("Sec-Fetch-Site") == "cross-site"
                or origin and origin.lower() not in (f"http://{host}", f"https://{host}")):
            self._json({"error": "Cette commande doit provenir de l’interface MAP Station."}, 403)
            return
        auth_action = path in ("/api/auth/setup", "/api/auth/login", "/api/auth/account",
                                    "/api/auth/password", "/api/auth/remember", "/api/auth/logout")
        if not auth_action:
            self._authorize()
        if parsed.path == "/api/library/upload":
            self._upload_music(parsed)
            return
        if self.headers.get_content_type() != "application/json":
            self._json({"error": "Envoyez une commande JSON."}, 415)
            return
        length = int(self.headers.get("Content-Length", 0))
        maximum = backups.MAX_BACKUP_SIZE if path == "/api/settings/restore" else MAX_BODY
        if not 0 < length <= maximum:
            self._json({"error": "Commande vide ou trop volumineuse."}, 413)
            return
        data = json.loads(self.rfile.read(length))
        if not isinstance(data, dict):
            raise StationError("Commande invalide.")
        if auth_action:
            self._auth_action(path, data)
            return
        station = self.server.station
        if path == GROUP_PATH:
            self._json(self.server.sync_group.action(data))
            return
        if path == MULTI_STATION_PATH:
            if self.embedded_api and data.get("action") not in ("save", "remove"):
                raise StationError("Ce réglage se fait depuis l’interface complète.", 403)
            self._json(self.server.sync_group.configure_registry(data))
            return
        if match := MULTI_PLAYER_PATH.fullmatch(path):
            self._json(self.server.multi_station.command(match[1], data))
            return
        if path == "/api/player":
            station.player_action(data)
        elif path == "/api/library/imports":
            if self.server.demo:
                raise StationError("Les fichiers déposés sont accessibles sur le Pi.", 409)
            station.remove_import(data.get("name"), data.get("revision"))
            self._json({"removed": True})
            return
        elif path == "/api/settings":
            station.settings(data)
            self.server.announce()
        elif path == "/api/settings/restore":
            if self.server.demo:
                raise StationError("La restauration est disponible sur le Pi.", 409)
            result = backups.restore(station, self.server.dlna, data)
            self.server.announce()
            self._json(result)
            return
        elif path == "/api/settings/share":
            sharing = self.server.sharing
            if not sharing:
                raise StationError("Le partage de réglages est disponible sur le Pi.", 409)
            result = sharing.action(data)
            if data.get("action") == "accept":
                self.server.announce()
            self._json(result)
            return
        elif path == "/api/mcp":
            self._json(self.server.mcp.configure(data.get("action")))
            return
        elif path == "/api/settings/player-api":
            self._json(self.server.player_api.configure(data))
            return
        elif path == "/api/settings/import-share":
            self._json(share_action(data, demo=self.server.demo,
                                    local_upload=not self.server.demo and station.local_music.available()))
            return
        elif path == "/api/external":
            station.external_action(data)
        elif path == "/api/bluetooth":
            station.bluetooth_action(data)
        elif path == "/api/bluetooth/devices":
            if self.server.demo:
                raise StationError("Le jumelage des appareils nécessite un récepteur Bluetooth.", 409)
            self._json(station.bluetooth_devices(data))
            return
        elif path == "/api/ytcast":
            if self.server.demo:
                raise StationError("Le récepteur YouTube est disponible sur le Pi.", 409)
            station.ytcast_action(data)
        elif path == "/api/airplay-output":
            if self.server.demo:
                raise StationError("Les sorties AirPlay 2 sont disponibles sur le Pi.", 409)
            station.airplay_output_action(data)
        elif path == "/api/matter-casting":
            self.server.matter_casting.action(data)
        elif path == "/api/outputs":
            self._json(station.select_output(data))
            return
        elif path == "/api/player/equalizer":
            if self.server.demo:
                raise StationError("L’égaliseur est disponible avec le lecteur de la station.", 409)
            self._json(station.change_equalizer(data))
            return
        elif path == "/api/player/equalizer/presets":
            if self.server.demo:
                raise StationError("Les préréglages sont disponibles avec le lecteur de la station.", 409)
            self._json({"presets": station.save_equalizer_preset(data)})
            return
        elif path == "/api/outputs/mixer":
            if self.server.demo:
                raise StationError("Le mixeur matériel nécessite une sortie ALSA.", 409)
            self._json(station.change_hardware_mixer(data))
            return
        elif path == "/api/update":
            self._json(request_update(self.server.state_dir, data, demo=self.server.demo))
            return
        elif path == "/api/restart":
            self._json(request_restart(self.server.state_dir, demo=self.server.demo), 202)
            return
        elif path == "/api/network-libraries":
            if self.server.demo:
                raise StationError("Les partages réseau sont configurables sur le Pi.", 409)
            self._json(station.network_library_action(data))
            return
        elif path == "/api/dlna":
            dlna = self.server.dlna
            if dlna is None:
                raise StationError("La détection DLNA est disponible sur le Pi.", 409)
            action = data.get("action")
            if action == "discover":
                self._json(dlna.discover())
            elif action == "add":
                self._json(dlna.add(data.get("id")))
            elif action == "remove":
                self._json(dlna.remove(data.get("id")))
            else:
                raise StationError("Commande DLNA inconnue.")
            return
        elif path in ("/api/dlna/play", "/api/dlna/folder"):
            dlna = self.server.dlna
            if dlna is None:
                raise StationError("La lecture DLNA est disponible sur le Pi.", 409)
            immediate = flag(data.get("immediate"))
            source, item = data.get("source"), data.get("id")
            if path == "/api/dlna/folder":
                tracks = dlna.folder_tracks(source, item)
                added = station.play_folder([dlna_entry(source, track) for track in tracks], immediate)
                self._json({**self._state(), "added": added})
                return
            track = dlna.track(source, item)
            station.play_episode(dlna_entry(source, track), immediate)
        elif path == "/api/podcasts/favorites":
            self._json(self.server.podcast_library.set_favorite(data.get("feed"), flag(data.get("enabled"))))
            return
        elif path == "/api/podcasts/status":
            self._json(self.server.podcast_library.set_read(data.get("feed"), data.get("key"), flag(data.get("read"))))
            return
        elif path == "/api/podcasts/play":
            immediate = flag(data.get("immediate"))
            episode = self.server.podcast_library.queued_episode(data.get("feed"), data.get("key"))
            if episode is None:
                raise StationError("Cet épisode ne figure plus dans le flux.", 404)
            station.play_episode(episode, immediate)
        elif path == "/api/radios":
            self._json(self.server.radios.action(data))
            return
        elif path == "/api/radios/play":
            entry = self.server.radios.entry(data.get("id"), verify=not self.server.demo)
            station.play_episode(entry, True)
        elif path == "/api/radios/cast":
            casting = self.server.matter_casting
            target = casting.status()["connected"]
            if not target or target["id"] != data.get("target"):
                raise StationError("Associez un récepteur Matter avant de diffuser.", 409)
            casting.launch(self.server.radios.casting_entry(data.get("id")), target["id"])
        else:
            self._json({"error": "Adresse inconnue."}, 404)
            return
        self._json(self._state())

    def _guard(self, operation):
        try:
            operation()
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True
        except AuthError as error:
            headers = {"Retry-After": "60"} if error.status == 429 else None
            self._json({"error": str(error), "code": error.code}, error.status, headers)
        except (UpdateError, ShareError) as error:
            self._json({"error": str(error)}, 409)
        except (StationError, LocalMusicError) as error:
            self._json({"error": str(error)}, error.status)
        except NetworkLibraryError as error:
            self._json({"error": str(error)}, error.status)
        except radios.RadioError as error:
            self._json({"error": str(error)}, error.status)
        except (podcasts.PodcastError, DlnaError) as error:
            self._json({"error": str(error)}, 422)
        except (ValueError, TypeError) as error:
            message = str(error) if isinstance(error, ValueError) and not isinstance(error, json.JSONDecodeError) else "Commande invalide."
            self._json({"error": message}, 400)
        except MpdError as error:
            self._json({"error": f"Le lecteur a refusé la commande. {redact_storage_message(str(error))}"}, 409)
        except OSError:
            LOG.exception("Le moteur audio est indisponible")
            self._json({"error": "Le moteur audio est indisponible."}, 503)
        except Exception:
            LOG.exception("Erreur de traitement")
            self._json({"error": "Une erreur interne a interrompu la commande."}, 500)

    def do_GET(self):
        self._guard(self._dispatch)

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        self._guard(lambda: self._dispatch(post=True))


def _options():
    parser = argparse.ArgumentParser(description=APP_NAME)
    parser.add_argument("--host", choices=("127.0.0.1", "0.0.0.0"), default="127.0.0.1")
    parser.add_argument("--port", type=int, default=os.environ.get("AUDIO_STATION_PORT", "8080"))
    parser.add_argument("--state", type=Path, default=Path.home() / ".local/state/audio-station")
    parser.add_argument("--music", type=Path, default=os.environ.get("AUDIO_STATION_MUSIC", "/srv/audio-station/music"))
    parser.add_argument("--device", default=os.environ.get("AUDIO_STATION_ALSA", "default"))
    parser.add_argument("--name", default=os.environ.get("AUDIO_STATION_NAME", "Cuisine"))
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--desktop", action="store_true")
    parser.add_argument("--bluetooth", action="store_true", default=os.environ.get("AUDIO_STATION_BLUETOOTH") == "1")
    parser.add_argument("--bluetooth-relay", default=os.environ.get("AUDIO_STATION_BLUETOOTH_RELAY"), metavar="SOCKET")
    audio_backends = ("alsa", "pulse", "null")
    parser.add_argument("--audio-backend", choices=audio_backends,
                        default=os.environ.get("AUDIO_STATION_AUDIO_BACKEND"))
    args = parser.parse_args()
    if args.audio_backend is not None and args.audio_backend not in audio_backends:
        parser.error("AUDIO_STATION_AUDIO_BACKEND doit valoir alsa, pulse ou null.")
    return args


def main():
    args = _options()
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    name = station_name(args.name)
    stop = threading.Event()

    def on_signal(*_):
        stop.set()

    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, on_signal)

    with contextlib.ExitStack() as resources:
        authenticate = not args.demo or args.host != "127.0.0.1"
        if authenticate:
            args.state.mkdir(mode=0o700, parents=True, exist_ok=True)
        if args.demo:
            station = DemoStation(name)
        else:
            runtime = Path(resources.enter_context(tempfile.TemporaryDirectory(prefix="as-", dir="/tmp")))
            station = Station(state=args.state.resolve(), runtime=runtime, music=args.music.resolve(),
                              name=name, device=args.device, desktop=args.desktop, backend=args.audio_backend,
                              bluetooth=args.bluetooth, bluetooth_relay=args.bluetooth_relay)
            hooks = resources.enter_context(Hooks(str(station.hook_endpoint), HookHandler))
            hooks.station = station
            threading.Thread(target=hooks.serve_forever, daemon=True).start()
            resources.callback(hooks.shutdown)
            resources.callback(station.close)
        auth = Authentication(args.state) if authenticate else None
        server = resources.enter_context(Server((args.host, args.port), station, auth))
        station.port = server.server_port
        server.announce()
        resources.callback(server.discovery.close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        resources.callback(server.shutdown)
        LOG.info("%s écoute sur http://%s:%s", APP_NAME, args.host, station.port)
        while not stop.is_set():
            if not args.demo:
                station.maintain()
            stop.wait(0.5)


if __name__ == "__main__":
    main()
