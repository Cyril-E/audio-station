from contextlib import contextmanager
from functools import lru_cache
import hashlib
import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit
import xml.etree.ElementTree as ET

from .mpd import seconds


APPLE_SEARCH = "https://itunes.apple.com/search"
MAX_FEED_BYTES = 8 * 1024 * 1024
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
def open_public(url, byte_range=None):
    headers = {"User-Agent": "AudioStation/1.0", "Accept-Encoding": "identity"}
    if byte_range:
        headers["Range"] = byte_range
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
            episodes.append({
                "key": key, "media": media, "title": (item.findtext("title") or title)[:350],
                "artist": title[:350], "duration": _duration(item.findtext(ITUNES + "duration", "")),
                "date": item.findtext("pubDate", ""),
            })
            break
    return {"title": title, "artist": channel.findtext(ITUNES + "author", ""), "episodes": episodes}


def feed(url):
    return _feed(url, int(time.time() // 300))
