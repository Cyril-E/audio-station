from contextlib import AbstractContextManager
from pathlib import Path
import socket


class MpdError(Exception):
    pass


class MpdCommandError(MpdError):
    """An explicit rejection from MPD."""


def argument(value):
    value = str(value)
    if any(char in value for char in "\n\r\0"):
        raise ValueError("Caractère interdit dans un argument MPD.")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def records(pairs, starters=("file",)):
    items = []
    for key, value in pairs:
        if key in starters:
            items.append({})
        if items:
            items[-1].setdefault(key, value)
    return items


def seconds(value):
    try:
        duration = float(value)
        return duration if 0 <= duration < float("inf") else 0.0
    except (ValueError, TypeError):
        return 0.0


def track(record):
    path = record["file"]
    return {
        "path": path,
        "id": int(record["id"]) if "id" in record else None,
        "title": record.get("title") or Path(path).stem,
        "artist": record.get("artist", ""),
        "albumArtist": record.get("albumartist", ""),
        "album": record.get("album", ""),
        "duration": seconds(record.get("duration", record.get("time"))),
        "source": "nas",
    }


class Mpd(AbstractContextManager):
    def __init__(self, endpoint):
        self.socket = None
        self.reader = None
        try:
            if isinstance(endpoint, tuple):
                self.socket = socket.create_connection(endpoint, timeout=3)
            else:
                self.socket = socket.socket(socket.AF_UNIX)
                self.socket.settimeout(3)
                self.socket.connect(str(endpoint))
            self.reader = self.socket.makefile("rb")
            if not self.reader.readline().startswith(b"OK MPD "):
                raise MpdError("Réponse inattendue du lecteur audio.")
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *exception):
        if self.reader is not None:
            self.reader.close()
        if self.socket is not None:
            self.socket.close()

    def _response(self, name, args):
        line = " ".join((name, *(argument(value) for value in args)))
        self.socket.sendall((line + "\n").encode())
        pairs = []
        payload = b""
        while True:
            line = self.reader.readline(65537)
            if line == b"OK\n":
                return pairs, payload
            if line.startswith(b"ACK "):
                raise MpdCommandError(line.decode("utf-8", "replace").strip().partition("} ")[2])
            if not line.endswith(b"\n"):
                raise MpdError("Réponse incomplète du lecteur audio.")
            key, _, value = line[:-1].decode("utf-8", "replace").partition(": ")
            if key == "binary":
                length = int(value)
                if not 0 <= length <= 512 * 1024:
                    raise MpdError("Bloc de pochette trop volumineux.")
                payload = self.reader.read(length)
                if len(payload) != length or self.reader.read(1) != b"\n":
                    raise MpdError("Pochette incomplète.")
            else:
                pairs.append((key.lower(), value))

    def command(self, name, *args):
        return self._response(name, args)[0]

    def cover(self, path):
        maximum = 4 * 1024 * 1024
        for command in ("readpicture", "albumart"):
            chunks = bytearray()
            try:
                while len(chunks) < maximum:
                    pairs, chunk = self._response(command, (path, len(chunks)))
                    size = int(dict(pairs).get("size", 0))
                    if not chunk or size > maximum:
                        break
                    chunks.extend(chunk)
                    if len(chunks) >= size:
                        return bytes(chunks)
            except MpdError:
                continue
        return None
