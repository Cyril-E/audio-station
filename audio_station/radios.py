"""Internet radio directory, favorites, and validated live streams."""

from collections import OrderedDict
from contextlib import ExitStack, contextmanager
from functools import lru_cache
import hashlib
import http.client
import ipaddress
import json
from pathlib import Path
import re
import threading
import time
import unicodedata
from urllib.parse import urlencode, urljoin, urlsplit

from . import podcasts
from .station import read_json, save_json


DIRECTORY_MIRRORS = ("https://all.api.radio-browser.info", "https://de1.api.radio-browser.info")
DIRECTORY_LIMIT = 200
RESULT_LIMIT = 240
MAX_DIRECTORY_BYTES = 1024 * 1024
MAX_FAVORITES = 200
CACHE_SECONDS = 300
STATION_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
CUSTOM_ID = re.compile(r"custom-[0-9a-f]{32}")
PRESET_ID = re.compile(r"fr-[a-z0-9-]{1,64}")
COUNTRY_CODE = re.compile(r"[A-Z]{2}")
SUPPORTED_CODECS = {"MP3", "AAC", "AAC+", "AAC-LC", "HE-AAC", "OGG", "VORBIS", "OPUS", "FLAC", "WAV"}
AUDIO_TYPES = {
    "application/octet-stream", "application/ogg", "audio/aac", "audio/aacp", "audio/aac-adts", "audio/flac",
    "audio/mp3", "audio/mpeg", "audio/mpeg3", "audio/ogg", "audio/opus", "audio/vorbis", "audio/wav",
    "audio/wave", "audio/vnd.wave", "audio/x-aac", "audio/x-aacp", "audio/x-flac", "audio/x-mp3", "audio/x-mpeg",
    "audio/x-ogg", "audio/x-wav",
}
PLAYLIST_TYPES = {"application/mpegurl", "application/x-mpegurl", "application/pls+xml", "audio/mpegurl",
                  "audio/x-mpegurl", "audio/x-scpls"}
PROBE_BYTES = 32 * 1024
MAX_STREAMS = 3
MP3_RATES = (44100, 48000, 32000)
MP3_BITRATES = {
    (True, 3): (32, 64, 96, 128, 160, 192, 224, 256, 288, 320, 352, 384, 416, 448),
    (True, 2): (32, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 384),
    (True, 1): (32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320),
    (False, 3): (32, 48, 56, 64, 80, 96, 112, 128, 144, 160, 176, 192, 224, 256),
    (False, 2): (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
    (False, 1): (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160),
}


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


def _name_key(name):
    plain = unicodedata.normalize("NFKD", name.casefold()).encode("ascii", "ignore").decode("ascii")
    key = " ".join(re.findall(r"[a-z0-9]+", plain))
    return re.sub(r"(?: (?:hd|hq|mp3|aac|\d+ ?kbps))+$", "", key)


def _stream_options(*urls):
    valid = {}
    for url in urls:
        try:
            valid.setdefault(_stream_url(url), None)
        except RadioError:
            continue
    return list(valid)[:MAX_STREAMS]


@lru_cache(maxsize=1)
def _french_presets():
    rows = json.loads(Path(__file__).with_name("radios_fr.json").read_text(encoding="utf-8"))
    stations, aliases = {}, {}
    for slug, name, codec, sources, names in rows:
        urls = _stream_options(*sources)
        if not urls:
            continue
        identifier = f"fr-{slug}"
        stations[identifier] = {"id": identifier, "name": name, "country": "France", "countryCode": "FR",
                                "codec": codec, "bitrate": 0, "url": urls[0], "alternates": urls[1:]}
        for alias in (name, *names):
            aliases.setdefault(_name_key(alias), identifier)
    return stations, aliases


def _curated(station):
    presets, aliases = _french_presets()
    identifier = station["id"]
    if identifier in presets:
        return presets[identifier]
    if STATION_ID.fullmatch(identifier) and station["countryCode"] == "FR":
        return presets.get(aliases.get(_name_key(station["name"])))
    return None


def _directory_station(data):
    if not isinstance(data, dict):
        return None
    identifier = data.get("stationuuid")
    name = _label(data.get("name"), 160)
    codec = _label(data.get("codec"), 16).upper()
    if (not isinstance(identifier, str) or not STATION_ID.fullmatch(identifier) or not name
            or data.get("hls") not in (None, 0, "0", "false") or (codec and codec not in SUPPORTED_CODECS)):
        return None
    urls = _stream_options(data.get("url_resolved"), data.get("url"))
    if not urls:
        return None
    country_code = _label(data.get("countrycode"), 2).upper()
    bitrate = data.get("bitrate")
    return {"id": identifier, "name": name, "country": _label(data.get("country"), 80),
            "countryCode": country_code if COUNTRY_CODE.fullmatch(country_code) else "",
            "codec": codec, "bitrate": bitrate if type(bitrate) is int and 0 < bitrate <= 4_000 else 0,
            "url": urls[0], "alternates": urls[1:]}


def _catalog(path, parameters):
    query = f"?{urlencode(parameters)}" if parameters else ""
    for mirror in DIRECTORY_MIRRORS:
        try:
            with podcasts.open_public(f"{mirror}{path}{query}") as (_, response):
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
    known_urls = set()
    for item in _catalog("/json/stations/search", parameters):
        station = _directory_station(item)
        if station is None:
            continue
        key = (station["countryCode"], _name_key(station["name"]))
        if previous := found.get(key):
            previous["alternates"] = _stream_options(previous["url"], *previous["alternates"],
                                                      station["url"], *station["alternates"])[1:]
        elif station["url"] not in known_urls:
            found[key] = station
            known_urls.add(station["url"])
    return tuple(found.values())


def _public(station):
    return {key: station[key] for key in ("id", "name", "country", "countryCode", "codec", "bitrate")}


class Radios:
    def __init__(self, state_dir):
        self._path = Path(state_dir) / "radios.json" if state_dir is not None else None
        self._lock = threading.RLock()
        self._saved = {}
        self._saved_aliases = {}
        for identifier, station in (read_json(self._path) if self._path else {}).items():
            current = _curated(station) or station
            self._saved.setdefault(current["id"], current)
            if identifier != current["id"]:
                self._saved_aliases[identifier] = current["id"]
        self._recent = OrderedDict()

    def _remember(self, stations):
        with self._lock:
            timestamp = time.monotonic()
            for station in stations:
                identifier = station["id"]
                self._recent[identifier] = (timestamp, station)
                self._recent.move_to_end(identifier)
            while len(self._recent) > RESULT_LIMIT:
                self._recent.popitem(last=False)

    def search(self, query, country):
        if not isinstance(query, str) or len(query) > 120:
            raise RadioError("La recherche est limitée à 120 caractères.")
        if not isinstance(country, str) or (country and not COUNTRY_CODE.fullmatch(country.upper())):
            raise RadioError("Choisissez un pays valide.")
        country = country.upper()
        query = query.strip()
        presets, aliases = _french_presets()
        query_key = _name_key(query)
        matching = {identifier for alias, identifier in aliases.items() if query_key in alias}
        found = {identifier: preset for identifier, preset in presets.items() if identifier in matching
                 and (country == "FR" or (not country and query))}
        try:
            for station in _search_catalog(query, country, int(time.time() // CACHE_SECONDS)):
                current = _curated(station) or station
                found.setdefault(current["id"], current)
        except RadioError:
            if not found:
                raise
        stations = list(found.values())[:RESULT_LIMIT]
        self._remember(stations)
        return [_public(station) for station in stations]

    def _resolve(self, identifier):
        if not isinstance(identifier, str) or not (
                STATION_ID.fullmatch(identifier) or CUSTOM_ID.fullmatch(identifier) or PRESET_ID.fullmatch(identifier)):
            raise RadioError("Identifiant de radio invalide.")
        identifier = self._saved_aliases.get(identifier, identifier)
        if preset := _french_presets()[0].get(identifier):
            return preset
        with self._lock:
            recent = self._recent.get(identifier)
            if recent and time.monotonic() - recent[0] <= CACHE_SECONDS:
                return recent[1]
            if saved := self._saved.get(identifier):
                return saved
        if STATION_ID.fullmatch(identifier) and (fresh := self._refresh_station(identifier)):
            return _curated(fresh) or fresh
        raise RadioError("Cette radio n’est plus disponible.", 404)

    def _refresh_station(self, identifier):
        for item in _catalog(f"/json/stations/byuuid/{identifier}", {"limit": 1}):
            if (station := _directory_station(item)) and station["id"] == identifier:
                self._remember([station])
                return station
        return None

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
            identifier = station["id"]
        elif action == "custom":
            station = self._custom(data)
            identifier = station["id"]
        elif action == "remove" and isinstance(identifier, str):
            station = None
            identifier = self._saved_aliases.get(identifier, identifier)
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

    def entry(self, identifier, *, verify=False):
        station = self._resolve(identifier)
        urls = _stream_options(station["url"], *station.get("alternates", ()))
        if not urls:
            raise RadioError("Cette radio n’a pas de flux disponible.", 502)
        chosen = urls[0]
        if verify:
            try:
                with open_first(urls) as (chosen, _):
                    pass
            except RadioError as error:
                if not STATION_ID.fullmatch(station["id"]):
                    raise
                try:
                    fresh = self._refresh_station(station["id"])
                except RadioError:
                    raise error from None
                if not fresh:
                    raise
                refreshed = _stream_options(fresh["url"], *fresh.get("alternates", ()))
                remaining = [url for url in refreshed if url not in urls]
                if not remaining:
                    raise
                with open_first(remaining) as (chosen, _):
                    urls = refreshed
        return {"key": hashlib.sha256(f"radio:{station['id']}".encode()).hexdigest()[:32],
                "title": station["name"], "media": chosen, "alternates": [url for url in urls if url != chosen],
                "artist": station["country"], "album": "", "source": "radio", "duration": 0}

    def casting_entry(self, identifier):
        station = self._resolve(identifier)
        urls = _stream_options(station["url"], *station.get("alternates", ()))
        secure_urls = [url for url in urls if urlsplit(url).scheme == "https"]
        if not secure_urls:
            raise RadioError("Matter Casting nécessite une adresse de flux direct HTTPS.", 415)
        with open_first(secure_urls, allow_playlist=False, https_only=True) as (url, _):
            return {"title": station["name"], "media": url}


def _container_format(data):
    if data.startswith(b"OggS"):
        return "audio/ogg"
    if data.startswith(b"fLaC"):
        return "audio/flac"
    if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        return "audio/wav"
    return None


def _audio_frame(data, offset):
    if offset + 7 > len(data) or data[offset] != 0xff or data[offset + 1] & 0xe0 != 0xe0:
        return None
    flags, rate_bits, fourth, fifth, sixth = data[offset + 1:offset + 6]
    if flags & 0xf6 == 0xf0:
        rate = (rate_bits >> 2) & 0xf
        length = ((fourth & 3) << 11) | (fifth << 3) | (sixth >> 5)
        if rate < 13 and length > (7 if flags & 1 else 9):
            return ("audio/aac", rate), length
        return None
    version, layer = (flags >> 3) & 3, (flags >> 1) & 3
    bitrate, rate = rate_bits >> 4, (rate_bits >> 2) & 3
    if version == 1 or not layer or bitrate in (0, 15) or rate == 3:
        return None
    sample_rate = MP3_RATES[rate] // {0: 4, 2: 2, 3: 1}[version]
    kbps = MP3_BITRATES[(version == 3, layer)][bitrate - 1]
    padding = (rate_bits >> 1) & 1
    if layer == 3:
        length = 4 * (12000 * kbps // sample_rate + padding)
    else:
        factor = 72000 if layer == 1 and version != 3 else 144000
        length = factor * kbps // sample_rate + padding
    return ("audio/mpeg", version, layer, rate), length


def icy_interval(response):
    value = response.getheader("icy-metaint")
    if value is None or value.strip() == "0":
        return 0
    if not re.fullmatch(r"[1-9][0-9]{0,7}", value.strip()):
        raise RadioError("Le flux contient un intervalle de métadonnées radio invalide.", 415)
    return int(value)


def _icy_audio(prefix, interval):
    audio = bytearray()
    offset = 0
    while offset < len(prefix):
        boundary = offset + interval
        audio.extend(prefix[offset:boundary])
        if boundary >= len(prefix):
            break
        offset = boundary + 1 + 16 * prefix[boundary]
    return audio


def _probe(response, interval=0):
    prefix = bytearray()
    deadline = time.monotonic() + 5
    while len(prefix) < PROBE_BYTES and time.monotonic() < deadline:
        block = response.read1(min(4096, PROBE_BYTES - len(prefix)))
        if not block:
            break
        prefix.extend(block)
        data = _icy_audio(prefix, interval) if interval else prefix
        if len(data) < 12:
            continue
        start = 0
        if data.startswith(b"ID3"):
            if any(part & 0x80 for part in data[6:10]):
                break
            size = (data[6] << 21) | (data[7] << 14) | (data[8] << 7) | data[9]
            start = 10 + size + (10 if data[5] & 0x10 else 0)
            if start + 12 > PROBE_BYTES:
                break
            if len(data) < start + 12:
                continue
        if mime := _container_format(data[start:start + 12]):
            return mime, bytes(prefix)
        # Icecast can attach a listener in the middle of a frame. Verify the next
        # header at the calculated distance before passing audio to MPD.
        for offset in range(start, len(data) - 6):
            frame = _audio_frame(data, offset)
            if frame and (following := _audio_frame(data, offset + frame[1])) and frame[0] == following[0]:
                # Forward ICY framing unaltered so MPD can read the title updates.
                return frame[0][0], bytes(prefix if interval or offset == start else prefix[offset:])
    raise RadioError("Le lien ne fournit pas un flux audio direct pris en charge.", 415)


def _playlist_urls(response, base):
    maximum = 16 * 1024
    body = response.read(maximum + 1)
    if len(body) > maximum:
        raise RadioError("La liste de flux de cette radio est trop volumineuse.", 415)
    urls = []
    for line in body.decode("utf-8-sig", errors="replace").splitlines():
        line = line.strip()
        if line.upper().startswith("#EXT-X-"):
            raise RadioError("Cette radio utilise un flux HLS.", 415)
        entry = re.fullmatch(r"File\d+\s*=\s*(.+)", line, re.IGNORECASE)
        if entry or line.lower().startswith(("http://", "https://", "/", "./", "../")):
            try:
                urls.append(urljoin(base, entry[1] if entry else line))
            except ValueError:
                continue
    urls = _stream_options(*urls)
    if not urls:
        raise RadioError("La liste ne contient aucun flux radio direct.", 415)
    return urls


@contextmanager
def open_live(url, *, allow_playlist=True, icy=False, https_only=False):
    """Check the live stream before forwarding any data to the local decoder."""
    try:
        with podcasts.open_public(_stream_url(url), icy=icy) as (resolved, response):
            if https_only and urlsplit(resolved).scheme != "https":
                raise RadioError("La radio redirige vers une adresse sans HTTPS.", 415)
            mime = (response.getheader("Content-Type") or "").partition(";")[0].strip().lower()
            encoding = (response.getheader("Content-Encoding") or "identity").strip().lower()
            if response.status != 200:
                raise RadioError("La radio n’a pas ouvert son flux audio.", 502)
            if allow_playlist and encoding == "identity" and (
                    mime in PLAYLIST_TYPES or urlsplit(resolved).path.lower().endswith((".m3u", ".pls"))):
                with open_first(_playlist_urls(response, resolved), allow_playlist=False, icy=icy) as (_, stream):
                    yield stream
                return
            if (mime and mime not in AUDIO_TYPES) or encoding != "identity":
                raise RadioError("Le lien ne fournit pas un flux audio direct pris en charge.", 415)
            interval = icy_interval(response)
            content_type, prefix = _probe(response, interval)
            yield content_type, response, prefix
    except (podcasts.PodcastError, OSError, http.client.HTTPException) as error:
        raise RadioError("Impossible de recevoir le flux de cette radio.", 502) from error


@contextmanager
def open_first(urls, *, allow_playlist=True, icy=False, https_only=False):
    last_error = None
    with ExitStack() as stack:
        for url in urls[:MAX_STREAMS]:
            try:
                stream = stack.enter_context(open_live(url, allow_playlist=allow_playlist, icy=icy, https_only=https_only))
            except RadioError as error:
                last_error = error
            else:
                yield url, stream
                return
    raise last_error or RadioError("Cette radio n’a pas de flux disponible.", 502)
