from contextlib import contextmanager
from functools import lru_cache
import hashlib
import http.client
import ipaddress
import json
from pathlib import Path
import re
import socket
import ssl
import threading
import time
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit
import xml.etree.ElementTree as ET

from .mpd import seconds


APPLE_SEARCH = "https://itunes.apple.com/search"
MAX_FEED_BYTES = 8 * 1024 * 1024
MAX_RESUME_POINTS = 2000
RESUME_SAVE_INTERVAL = 5
REDIRECTS = {301, 302, 303, 307, 308}
TLS = ssl.create_default_context()
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"


class PodcastError(ValueError):
    pass


def public_url(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 4096:
        raise PodcastError("Indiquez une adresse de flux valide.")
    if any(char.isspace() or ord(char) < 32 for char in value):
        raise PodcastError("Adresse de flux invalide.")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as err:
        raise PodcastError("Adresse de flux invalide.") from err
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None:
        raise PodcastError("Utilisez un flux public HTTP ou HTTPS.")
    if port is not None and port not in (80, 443):
        raise PodcastError("Utilisez le port HTTP ou HTTPS standard.")
    return parsed


def _connect(parsed, headers):
    secure = parsed.scheme == "https"
    host = parsed.hostname.encode("idna").decode("ascii")
    port = parsed.port or (443 if secure else 80)
    target = urlunsplit(("", "", parsed.path or "/", parsed.query, ""))
    if not target.isascii():
        raise PodcastError("L’adresse du flux doit encoder ses espaces et caractères spéciaux.")
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for family, kind, protocol, _, address in addresses:
        value = ipaddress.ip_address(address[0].split("%")[0])
        if not value.is_global or value.is_multicast:
            raise PodcastError("Les flux locaux et privés sont exclus.")
    last_error = None
    for family, kind, protocol, _, address in addresses[:4]:
        if secure:
            connection = http.client.HTTPSConnection(host, port, timeout=8, context=TLS)
        else:
            connection = http.client.HTTPConnection(host, port, timeout=8)
        sock = socket.socket(family, kind, protocol)
        sock.settimeout(5)
        try:
            sock.connect(address)
            if secure:
                sock = TLS.wrap_socket(sock, server_hostname=host)
            sock.settimeout(12)
            connection.sock = sock
            connection.request("GET", target, headers=headers)
            return connection, connection.getresponse()
        except (OSError, http.client.HTTPException) as err:
            last_error = err
            sock.close()
            connection.close()
    raise PodcastError("Le serveur du podcast ne répond pas.") from last_error


@contextmanager
def open_public(url, byte_range=None, *, icy=False):
    headers = {"User-Agent": "AudioStation/1.0", "Accept-Encoding": "identity"}
    if byte_range:
        headers["Range"] = byte_range
    if icy:
        headers["Icy-MetaData"] = "1"
    visited = set()
    for _ in range(12):
        parsed = public_url(url)
        if url in visited:
            break
        visited.add(url)
        try:
            connection, response = _connect(parsed, headers)
        except (OSError, http.client.HTTPException) as err:
            raise PodcastError("Le serveur du podcast ne répond pas.") from err
        try:
            if response.status in REDIRECTS and response.getheader("Location"):
                next_url = urljoin(url, response.getheader("Location"))
                if parsed.scheme == "https" and urlsplit(next_url).scheme != "https":
                    raise PodcastError("Le flux HTTPS redirige vers une adresse non chiffrée.")
                url = next_url
                continue
            yield url, response
            return
        finally:
            connection.close()
    raise PodcastError("Le flux redirige trop de fois.")


def _document(url, maximum):
    try:
        with open_public(url) as (final_url, response):
            if response.status != 200:
                raise PodcastError(f"Le service a répondu HTTP {response.status}.")
            document = response.read(maximum + 1)
    except (OSError, http.client.HTTPException) as err:
        raise PodcastError("Le téléchargement du flux a échoué.") from err
    if len(document) > maximum:
        raise PodcastError("Le flux dépasse la taille maximale.")
    return final_url, document


@lru_cache(maxsize=48)
def _search(query, country, _period):
    query_string = urlencode({"term": query, "media": "podcast", "entity": "podcast",
                              "country": country, "limit": 24})
    _, raw = _document(f"{APPLE_SEARCH}?{query_string}", 2 * 1024 * 1024)
    try:
        response = json.loads(raw)
    except (ValueError, TypeError) as err:
        raise PodcastError("Le catalogue Apple Podcasts a renvoyé une réponse inattendue.") from err
    shows = []
    for show in response.get("results", []):
        if not show.get("feedUrl"):
            continue
        shows.append({
            "title": show.get("collectionName") or show.get("trackName") or "Podcast",
            "artist": show.get("artistName", ""),
            "feed": show["feedUrl"],
        })
    return shows


def search(query, country):
    query = query.strip()[:120]
    if len(query) < 2:
        raise PodcastError("Saisissez au moins deux caractères.")
    if not re.fullmatch("[A-Z]{2}", country):
        raise PodcastError("Choisissez un pays de catalogue valide.")
    return _search(query, country, int(time.time() // 600))


def _duration(raw):
    parts = raw.split(":")
    if not 1 <= len(parts) <= 3 or any(not re.fullmatch("[0-9]{1,8}", part) for part in parts):
        return 0
    return seconds(sum(int(value) * 60 ** index for index, value in enumerate(reversed(parts))))


@lru_cache(maxsize=24)
def _feed(url, _period):
    base, raw = _document(url, MAX_FEED_BYTES)
    if re.search(br"<\s*!\s*(DOCTYPE|ENTITY)\b", raw.replace(b"\0", b""), re.I):
        raise PodcastError("Ce format de flux RSS n’est pas pris en charge.")
    try:
        channel = ET.fromstring(raw).find("channel")
    except (ET.ParseError, LookupError) as err:
        raise PodcastError("Ce lien ne renvoie pas un flux RSS de podcast.") from err
    if channel is None:
        raise PodcastError("Aucun canal RSS de podcast trouvé.")
    title = channel.findtext("title") or "Podcast"
    episodes = []
    ids = set()
    for item in channel.findall("item"):
        for enclosure in item.findall("enclosure"):
            kind = enclosure.get("type", "").lower()
            if kind and not (kind.startswith("audio/") or kind == "application/octet-stream"):
                continue
            media = urljoin(base, enclosure.get("url", ""))
            if media == base:
                continue
            try:
                public_url(media)
            except PodcastError:
                continue
            key = hashlib.sha256(media.encode()).hexdigest()[:32]
            if key in ids:
                break
            ids.add(key)
            guid = (item.findtext("guid") or "").strip()
            episodes.append({
                "key": key, "statusKey": hashlib.sha256(guid.encode()).hexdigest()[:32] if guid else key,
                "media": media, "title": (item.findtext("title") or title)[:350],
                "artist": title[:350], "duration": _duration(item.findtext(ITUNES + "duration", "")),
                "date": item.findtext("pubDate", ""),
            })
            break
    return {"title": title[:350], "artist": channel.findtext(ITUNES + "author", "")[:350], "episodes": episodes}


def feed(url):
    return _feed(url, int(time.time() // 300))


def _feed_address(url):
    return public_url(url).geturl().split("#", 1)[0]


def _show_id(url):
    return hashlib.sha256(url.encode()).hexdigest()[:32]


class PodcastLibrary:
    """Persist podcasts, read markers and per-episode resume positions."""

    def __init__(self, state_dir, read_json, save_json):
        self.path = Path(state_dir) / "podcasts.json" if state_dir is not None else None
        self.progress_path = Path(state_dir) / "podcast-progress.json" if state_dir is not None else None
        self._shows = read_json(self.path) if self.path else {}
        self._positions = read_json(self.progress_path) if self.progress_path else {}
        if not isinstance(self._positions, dict):
            self._positions = {}
        self._progress_dirty = False
        self._next_progress_save = 0
        self._save_json = save_json
        self._lock = threading.RLock()
        self.revision = 0

    def _store(self, identifier, show):
        if self._shows.get(identifier) == show:
            return
        updated = {**self._shows, identifier: show}
        if self.path:
            self._save_json(self.path, updated)
        self._shows = updated
        self.revision += 1

    @staticmethod
    def _catalog(url, data):
        return {
            "feed": url, "title": data["title"], "artist": data["artist"],
            "known": sorted({episode["statusKey"] for episode in data["episodes"]}),
        }

    def overview(self, url=""):
        identifier = _show_id(_feed_address(url)) if url else None
        with self._lock:
            favorites = [
                {**{key: show[key] for key in ("feed", "title", "artist")},
                 "unread": len(set(show["known"]).difference(show["read"]))}
                for show in self._shows.values() if show["favorite"]
            ]
            favorites.sort(key=lambda show: (show["title"].casefold(), show["feed"]))
            current = self._shows.get(identifier, {})
            prefix = f"{identifier}:"
            resume = {key[len(prefix):]: position for key, position in self._positions.items()
                      if key.startswith(prefix)} if identifier else {}
            return {"favorites": favorites, "favorite": current.get("favorite", False),
                    "read": current.get("read", []), "resume": resume, "revision": self.revision}

    @staticmethod
    def _progress_key(episode):
        show, key = episode.get("_podcast_show"), episode.get("_podcast_episode")
        return f"{show}:{key}" if show and key else episode["key"]

    def resume_position(self, episode):
        with self._lock:
            return seconds(self._positions.get(self._progress_key(episode), self._positions.get(episode["key"])))

    def remember_position(self, episode, position):
        key = self._progress_key(episode)
        position = round(seconds(position), 1)
        with self._lock:
            legacy = episode["key"] if key != episode["key"] else None
            previous = self._positions.pop(legacy, None)
            if previous is None and position == self._positions.get(key, 0):
                return
            self._positions.pop(key, None)
            if position:
                self._positions[key] = position
            while len(self._positions) > MAX_RESUME_POINTS:
                self._positions.pop(next(iter(self._positions)))
            self._progress_dirty = True

    def flush_progress(self, *, force=False):
        with self._lock:
            now = time.monotonic()
            if self._progress_dirty and (force or now >= self._next_progress_save):
                if self.progress_path:
                    self._save_json(self.progress_path, self._positions)
                self._progress_dirty = False
                self._next_progress_save = now + RESUME_SAVE_INTERVAL
                self.revision += 1

    def browse(self, url):
        url = _feed_address(url)
        data = feed(url)
        identifier = _show_id(url)
        with self._lock:
            if current := self._shows.get(identifier):
                if current["favorite"]:
                    self._store(identifier, {**current, **self._catalog(url, data)})
            favorites = self.overview(url)
            return {
                "title": data["title"], "artist": data["artist"], "feed": url,
                "episodes": [{**{key: value for key, value in entry.items() if key != "media"},
                              "resumeAt": seconds(self._positions.get(f"{identifier}:{entry['statusKey']}",
                                                                       self._positions.get(entry["key"])))}
                             for entry in data["episodes"]],
                **favorites,
            }

    def set_favorite(self, url, enabled):
        url = _feed_address(url)
        identifier = _show_id(url)
        catalog = self._catalog(url, feed(url)) if enabled else {}
        with self._lock:
            current = self._shows.get(identifier)
            if current or enabled:
                self._store(identifier, {"read": [], **(current or {}), **catalog, "favorite": enabled})
            return self.overview(url)

    def set_read(self, url, key, read):
        url = _feed_address(url)
        identifier = _show_id(url)
        data = feed(url)
        catalog = self._catalog(url, data)
        if key is None:
            if not read:
                raise PodcastError("Précisez l’épisode à marquer comme non lu.")
            keys = catalog["known"]
        else:
            episode = next((entry for entry in data["episodes"] if entry["key"] == key), None)
            if episode is None:
                raise PodcastError("Cet épisode ne figure plus dans le flux.")
            keys = (episode["statusKey"],)
        with self._lock:
            current = self._shows.get(identifier)
            if not current or not current["favorite"]:
                raise PodcastError("Ajoutez ce podcast aux favoris pour suivre ses épisodes.")
            marked = set(current["read"])
            if read:
                marked.update(keys)
            else:
                marked.difference_update(keys)
            self._store(identifier, {**current, **catalog, "read": sorted(marked)})
            return self.overview(url)

    @staticmethod
    def queued_episode(url, key):
        url = _feed_address(url)
        episode = next((item for item in feed(url)["episodes"] if item["key"] == key), None)
        if episode is None:
            return None
        return {**episode, "_podcast_show": _show_id(url), "_podcast_episode": episode["statusKey"]}

    def mark_playing(self, episode):
        identifier = episode.get("_podcast_show")
        key = episode.get("_podcast_episode")
        with self._lock:
            current = self._shows.get(identifier)
            if not current or not current["favorite"] or not key:
                return False
            if key not in current["read"]:
                self._store(identifier, {**current, "read": sorted([*current["read"], key])})
            return True
