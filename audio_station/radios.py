"""Internet radio directory, favorites, and validated live streams."""

from collections import OrderedDict
from contextlib import contextmanager
from functools import lru_cache
import hashlib
import http.client
import ipaddress
import json
from pathlib import Path
import re
import threading
import time
from urllib.parse import urlencode

from . import podcasts
from .station import read_json, save_json


DIRECTORY_MIRRORS = ("https://all.api.radio-browser.info", "https://de1.api.radio-browser.info")
DIRECTORY_LIMIT = 60
RESULT_LIMIT = 30
MAX_DIRECTORY_BYTES = 512 * 1024
MAX_FAVORITES = 200
CACHE_SECONDS = 300
STATION_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
CUSTOM_ID = re.compile(r"custom-[0-9a-f]{32}")
COUNTRY_CODE = re.compile(r"[A-Z]{2}")
SUPPORTED_CODECS = {"MP3", "AAC", "AAC+", "AAC-LC", "HE-AAC", "OGG", "VORBIS", "OPUS", "FLAC", "WAV"}
AUDIO_TYPES = {
    "application/octet-stream", "application/ogg", "audio/aac", "audio/aacp", "audio/aac-adts", "audio/flac",
    "audio/mp3", "audio/mpeg", "audio/mpeg3", "audio/ogg", "audio/opus", "audio/vorbis", "audio/wav",
    "audio/wave", "audio/vnd.wave", "audio/x-aac", "audio/x-flac", "audio/x-mpeg", "audio/x-ogg", "audio/x-wav",
}
PROBE_BYTES = 16 * 1024


class RadioError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _stream_url(value):
    try:
        parsed = podcasts.public_url(value)
    except podcasts.PodcastError as error:
        raise RadioError(str(error)) from error
    host = parsed.hostname.rstrip(".")
    if "\\" in value or host == "localhost" or host.endswith((".local", ".localhost")):
        raise RadioError("Indiquez le lien direct d’une radio publique.")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if "." not in host or re.fullmatch(r"[0-9.]+", host):
            raise RadioError("Indiquez le lien direct d’une radio publique.") from None
    else:
        if not address.is_global or address.is_multicast:
            raise RadioError("Les adresses locales et privées ne sont pas des radios publiques.")
    return parsed._replace(fragment="").geturl()


def _label(value, length):
    if not isinstance(value, str):
        return ""
    return " ".join("".join(char for char in value if char.isprintable() or char.isspace()).split())[:length]


def _directory_station(data):
    if not isinstance(data, dict):
        return None
    identifier = data.get("stationuuid")
    name = _label(data.get("name"), 160)
    codec = _label(data.get("codec"), 16).upper()
    if (not isinstance(identifier, str) or not STATION_ID.fullmatch(identifier) or not name
            or data.get("hls") not in (None, 0, "0", "false") or (codec and codec not in SUPPORTED_CODECS)):
        return None
    try:
        url = _stream_url(data.get("url_resolved") or data.get("url"))
    except RadioError:
        return None
    country_code = _label(data.get("countrycode"), 2).upper()
    bitrate = data.get("bitrate")
    return {"id": identifier, "name": name, "country": _label(data.get("country"), 80),
            "countryCode": country_code if COUNTRY_CODE.fullmatch(country_code) else "",
            "codec": codec, "bitrate": bitrate if type(bitrate) is int and 0 < bitrate <= 4_000 else 0, "url": url}


def _catalog(path, parameters):
    for mirror in DIRECTORY_MIRRORS:
        try:
            with podcasts.open_public(f"{mirror}{path}?{urlencode(parameters)}") as (_, response):
                if response.status != 200:
                    continue
                body = response.read(MAX_DIRECTORY_BYTES + 1)
            if len(body) <= MAX_DIRECTORY_BYTES:
                data = json.loads(body)
                if isinstance(data, list):
                    return data[:DIRECTORY_LIMIT]
        except (podcasts.PodcastError, OSError, http.client.HTTPException, ValueError, RecursionError):
            continue
    raise RadioError("L’annuaire des radios est momentanément indisponible.", 502)


@lru_cache(maxsize=48)
def _search_catalog(query, country, _period):
    parameters = {"hidebroken": "true", "limit": DIRECTORY_LIMIT, "order": "clickcount", "reverse": "true"}
    if query:
        parameters["name"] = query
    if country:
        parameters["countrycode"] = country
    found = {}
    for item in _catalog("/json/stations/search", parameters):
        if station := _directory_station(item):
            found.setdefault(station["id"], station)
    return tuple(found.values())[:RESULT_LIMIT]


def _public(station):
    return {key: station[key] for key in ("id", "name", "country", "countryCode", "codec", "bitrate")}


class Radios:
    def __init__(self, state_dir):
        self._path = Path(state_dir) / "radios.json" if state_dir is not None else None
        self._lock = threading.RLock()
        self._saved = read_json(self._path) if self._path else {}
        self._recent = OrderedDict()

    def _remember(self, stations):
        with self._lock:
            timestamp = time.monotonic()
            for station in stations:
                identifier = station["id"]
                self._recent[identifier] = (timestamp, station)
                self._recent.move_to_end(identifier)
            while len(self._recent) > 240:
                self._recent.popitem(last=False)

    def search(self, query, country):
        if not isinstance(query, str) or len(query) > 120:
            raise RadioError("La recherche est limitée à 120 caractères.")
        if not isinstance(country, str) or (country and not COUNTRY_CODE.fullmatch(country.upper())):
            raise RadioError("Choisissez un pays valide.")
        stations = _search_catalog(query.strip(), country.upper(), int(time.time() // CACHE_SECONDS))
        self._remember(stations)
        return [_public(station) for station in stations]

    def _resolve(self, identifier):
        if not isinstance(identifier, str) or not (STATION_ID.fullmatch(identifier) or CUSTOM_ID.fullmatch(identifier)):
            raise RadioError("Identifiant de radio invalide.")
        with self._lock:
            recent = self._recent.get(identifier)
            if recent and time.monotonic() - recent[0] <= CACHE_SECONDS:
                return recent[1]
            if saved := self._saved.get(identifier):
                return saved
        if STATION_ID.fullmatch(identifier):
            for item in _catalog("/json/stations/byuuid", {"uuids": identifier}):
                if (station := _directory_station(item)) and station["id"] == identifier:
                    self._remember([station])
                    return station
        raise RadioError("Cette radio n’est plus disponible.", 404)

    def favorites(self):
        with self._lock:
            return [_public(station) for station in sorted(self._saved.values(), key=lambda row: row["name"].casefold())]

    @staticmethod
    def _custom(data):
        name = _label(data.get("name"), 160)
        if not name:
            raise RadioError("Indiquez le nom de la radio.")
        url = _stream_url(data.get("url"))
        identifier = "custom-" + hashlib.sha256(url.encode()).hexdigest()[:32]
        return {"id": identifier, "name": name, "country": "", "countryCode": "", "codec": "", "bitrate": 0, "url": url}

    def action(self, data):
        action = data.get("action")
        identifier = data.get("id")
        if action == "add":
            station = self._resolve(identifier)
        elif action == "custom":
            station = self._custom(data)
            identifier = station["id"]
        elif action == "remove" and isinstance(identifier, str):
            station = None
        else:
            raise RadioError("Commande radio inconnue.")
        with self._lock:
            updated = dict(self._saved)
            if station is None:
                updated.pop(identifier, None)
            else:
                if identifier not in updated and len(updated) >= MAX_FAVORITES:
                    raise RadioError("La liste des radios favorites est pleine.", 409)
                updated[identifier] = station
            if updated != self._saved:
                if self._path:
                    save_json(self._path, updated)
                self._saved = updated
            return self.favorites()

    def entry(self, identifier):
        station = self._resolve(identifier)
        return {"key": hashlib.sha256(f"radio:{identifier}".encode()).hexdigest()[:32],
                "title": station["name"], "media": _stream_url(station["url"]), "artist": station["country"],
                "album": "", "source": "radio", "duration": 0}


def _audio_format(data):
    if data.startswith(b"OggS"):
        return "audio/ogg"
    if data.startswith(b"fLaC"):
        return "audio/flac"
    if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        return "audio/wav"
    if len(data) >= 3 and data[0] == 0xff and data[1] & 0xe0 == 0xe0:
        if data[1] & 0xf6 == 0xf0:
            return "audio/aac"
        if data[1] & 0x18 != 0x08 and data[1] & 0x06 and data[2] & 0x0c != 0x0c:
            return "audio/mpeg"
    return None


def _probe(response):
    prefix = bytearray()
    deadline = time.monotonic() + 5
    minimum = 12
    while len(prefix) < minimum and time.monotonic() < deadline:
        block = response.read1(min(4096, PROBE_BYTES - len(prefix)))
        if not block:
            break
        prefix.extend(block)
        if len(prefix) >= 10 and prefix.startswith(b"ID3"):
            if any(part & 0x80 for part in prefix[6:10]):
                break
            size = (prefix[6] << 21) | (prefix[7] << 14) | (prefix[8] << 7) | prefix[9]
            start = 10 + size + (10 if prefix[5] & 0x10 else 0)
            minimum = start + 12
            if minimum > PROBE_BYTES:
                break
            if len(prefix) >= minimum and (mime := _audio_format(prefix[start:])):
                return mime, bytes(prefix)
        elif len(prefix) >= 12 and (mime := _audio_format(prefix)):
            return mime, bytes(prefix)
    raise RadioError("Le lien ne fournit pas un flux audio direct pris en charge.", 415)


@contextmanager
def open_live(url):
    """Check the live stream before forwarding any data to the local decoder."""
    try:
        with podcasts.open_public(_stream_url(url)) as (_, response):
            mime = (response.getheader("Content-Type") or "").partition(";")[0].strip().lower()
            encoding = (response.getheader("Content-Encoding") or "identity").strip().lower()
            if response.status != 200:
                raise RadioError("La radio n’a pas ouvert son flux audio.", 502)
            if (mime and mime not in AUDIO_TYPES) or encoding != "identity":
                raise RadioError("Le lien ne fournit pas un flux audio direct pris en charge.", 415)
            content_type, prefix = _probe(response)
            yield content_type, response, prefix
    except (podcasts.PodcastError, OSError, http.client.HTTPException) as error:
        raise RadioError("Impossible de recevoir le flux de cette radio.", 502) from error
