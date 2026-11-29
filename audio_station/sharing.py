"""Offer a portable configuration to a nearby Audio Station."""

from base64 import b64decode, b64encode
from contextlib import closing
from hashlib import sha256
import hmac
import http.client
from ipaddress import IPv4Address
import json
import math
import re
import secrets
import threading
import time

from . import backups
from .discovery import local_address
from .station import StationError, flag, station_name
from .updates import UpdateError, _version


OFFER_PATH = "/api/station-share/offer"
MAX_OFFER_SIZE = 4 * ((backups.MAX_BACKUP_SIZE + 18) // 3) + 1024
LIFETIME = 300
NONCE_SIZE = 12
CONTEXT = b"audio-station/settings-share/v1\0"
IDENTIFIER = re.compile(r"[0-9a-f]{32}")
CODE = re.compile(r"[0-9a-fA-F]{32}")
MODES = ("system", "light", "dark")
PALETTES = ("maison", "forest", "ocean", "plum", "sunset")


def _crypto():
    try:
        from cryptography.exceptions import InvalidTag
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as error:
        raise StationError("Le partage nécessite le paquet python3-cryptography.", 503) from error
    return AESGCM, InvalidTag


def _associated_data(target):
    return CONTEXT + b"offer\0" + target.encode("ascii")


def _key(secret):
    return hmac.digest(secret, CONTEXT + b"encryption key", "sha256")


def _receipt(secret, target, nonce, ciphertext):
    message = CONTEXT + b"receipt\0" + target.encode("ascii") + nonce + sha256(ciphertext).digest()
    return hmac.digest(secret, message, "sha256").hex()


def _encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _invitation_secret(value):
    if isinstance(value, str) and len(value) <= 80:
        normalized = re.sub(r"[\s-]", "", value)
        if CODE.fullmatch(normalized):
            return bytes.fromhex(normalized)
    raise StationError("Le code de réception est invalide.")


def _appearance(value):
    if value is None:
        return None
    if not isinstance(value, dict) or value.get("mode") not in MODES or value.get("palette") not in PALETTES:
        raise StationError("Les réglages d’apparence sont invalides.")
    return {"mode": value["mode"], "palette": value["palette"]}


def _read_received(data):
    if not isinstance(data, dict):
        raise StationError("Le partage reçu est invalide.")
    source_name = station_name(data.get("sourceName"), "Le nom de la station d’envoi")
    appearance = _appearance(data.get("appearance"))
    include_identity = flag(data.get("includeIdentity"))
    include_output = flag(data.get("includeOutput"))
    backup = data.get("backup")
    if (not isinstance(backup, dict) or backup.get("format") != backups.FORMAT
            or type(backup.get("schema")) is not int or backup["schema"] != backups.SCHEMA
            or not isinstance(backup.get("shares"), list) or not isinstance(backup.get("dlna"), list)
            or (include_identity and not isinstance(backup.get("station"), dict))
            or (include_output and not isinstance(backup.get("output"), dict))):
        raise StationError("La sauvegarde reçue est invalide.")
    summary = {
        "sourceName": source_name,
        "includeIdentity": include_identity,
        "includeOutput": include_output,
        "includeAppearance": appearance is not None,
        "shareCount": len(backup["shares"]),
        "dlnaCount": len(backup["dlna"]),
    }
    return summary, backup, appearance


class SettingsSharing:
    def __init__(self, station, dlna, discovery):
        self.station = station
        self.dlna = dlna
        self.discovery = discovery
        self.lock = threading.Lock()
        self._clear()

    def _clear(self):
        self.secret = None
        self.incoming = None
        self.deadline = 0

    def _status(self):
        expires = math.ceil(self.deadline - time.monotonic())
        if expires <= 0:
            self._clear()
            return {"status": "idle"}
        if self.incoming is not None:
            return {"status": "pending", "expiresIn": expires, "incoming": dict(self.incoming[0])}
        return {"status": "waiting", "expiresIn": expires}

    def status(self):
        with self.lock:
            return self._status()

    def action(self, data):
        action = data.get("action")
        if action == "send":
            return self._send(data)
        with self.lock:
            status = self._status()["status"]
            if action in ("accept", "cancel") and (status == "pending" or data.get("offerId") is not None):
                if status != "pending" or data.get("offerId") != self.incoming[0]["offerId"]:
                    raise StationError("Ce partage a changé ou expiré. Vérifiez les réglages reçus.", 409)
            if action == "receive":
                if status == "pending":
                    raise StationError("Décidez d’abord du partage en attente.", 409)
                _crypto()
                self.secret = secrets.token_bytes(16)
                self.deadline = time.monotonic() + LIFETIME
                code = self.secret.hex().upper()
                return {**self._status(), "code": "-".join(code[i:i + 4] for i in range(0, len(code), 4))}
            if action == "cancel":
                self._clear()
                return {"status": "idle"}
            if action == "accept":
                if status != "pending":
                    raise StationError("Aucun partage à appliquer ou délai expiré.", 409)
                return self._accept()
        raise StationError("Cette action de partage est inconnue.")

    def _accept(self):
        summary, received, appearance = self.incoming
        backup = dict(received)
        with self.station.lock:
            if not summary["includeIdentity"]:
                backup["station"] = {key: self.station.preferences[key] for key in backups.PREFERENCES}
            if not summary["includeOutput"]:
                backup["output"] = {"backend": self.station.backend, "device": self.station.device}
            result = backups.restore(self.station, self.dlna, backup)
        self._clear()
        return {"status": "idle", **result, "appearance": appearance}

    def _target(self, target):
        if not isinstance(target, str) or not IDENTIFIER.fullmatch(target) or target == self.discovery.id:
            raise StationError("Sélectionnez une autre station détectée.")
        station = next((record for record in self.discovery.scan() if record["id"] == target), None)
        if station is None:
            raise StationError("Cette station n’est plus détectée sur le réseau.", 404)
        if station.get("sharing") is not True:
            raise StationError("Cette station ne prend pas en charge le partage. Vérifiez sa version.", 409)
        try:
            address = IPv4Address(station["address"])
        except (ValueError, TypeError) as error:
            raise StationError("L’adresse de la station détectée est invalide.", 409) from error
        port = station["port"]
        if not local_address(address) or type(port) is not int or not 1 <= port <= 65535:
            raise StationError("L’adresse de la station détectée est invalide.", 409)
        return str(address), port, station.get("version")

    def _send(self, data):
        secret = _invitation_secret(data.get("code"))
        include_identity = flag(data.get("includeIdentity"))
        include_output = flag(data.get("includeOutput"))
        appearance = _appearance(data.get("appearance"))
        encryptor, _ = _crypto()
        target = data.get("target")
        address, port, version = self._target(target)
        if appearance and appearance["palette"] == "maison":
            try:
                supports_maison = _version(version) >= (1, 5, 1)
            except UpdateError:
                supports_maison = False
            if not supports_maison:
                appearance = None
        backup = backups.create(self.station, self.dlna)
        source_name = backup["station"]["name"]
        if not include_identity:
            del backup["station"]
        if not include_output:
            del backup["output"]

        payload = _encode({
            "sourceName": source_name, "backup": backup, "appearance": appearance,
            "includeIdentity": include_identity, "includeOutput": include_output,
        })
        if len(payload) > backups.MAX_BACKUP_SIZE:
            raise StationError("Les réglages sont trop volumineux pour être partagés.", 413)
        nonce = secrets.token_bytes(NONCE_SIZE)
        ciphertext = encryptor(_key(secret)).encrypt(nonce, payload, _associated_data(target))
        body = _encode({"target": target, "packet": b64encode(nonce + ciphertext).decode("ascii")})
        expected = _receipt(secret, target, nonce, ciphertext)
        result = self._post_offer(address, port, body, expected)
        if appearance is None and data.get("appearance") is not None:
            result["warning"] = "La palette Maison nécessite la version 1.5.1 ou ultérieure sur la station destinataire."
        return result

    @staticmethod
    def _post_offer(address, port, body, expected):
        try:
            with closing(http.client.HTTPConnection(address, port, timeout=6)) as connection:
                connection.request("POST", OFFER_PATH, body=body, headers={
                    "Content-Type": "application/json", "Accept": "application/json",
                })
                with connection.getresponse() as response:
                    if response.status in (401, 404, 405):
                        raise StationError("Cette station ne prend pas en charge le partage. Vérifiez sa version.", 409)
                    if response.status == 403:
                        raise StationError("Code refusé. Créez un nouveau code sur la station de réception.", 409)
                    if response.status == 409:
                        raise StationError("La station de réception attend déjà une décision.", 409)
                    if response.status != 200:
                        raise StationError("La station de réception n’a pas enregistré le partage.", 502)
                    reply = json.loads(response.read(513))
        except (OSError, http.client.HTTPException, UnicodeError, json.JSONDecodeError, RecursionError) as error:
            raise StationError("La station de réception ne répond pas correctement.", 502) from error
        receipt = reply.get("receipt") if isinstance(reply, dict) else None
        if not isinstance(receipt, str) or not re.fullmatch(r"[0-9a-f]{64}", receipt) or not hmac.compare_digest(expected, receipt):
            raise StationError("Impossible de confirmer la réception par la station sélectionnée.", 502)
        return {"sent": True}

    def offer(self, data):
        target = data.get("target")
        if not self.discovery.id or target != self.discovery.id:
            raise StationError("Le partage n’est pas destiné à cette station.", 403)
        with self.lock:
            status = self._status()["status"]
            if status == "pending":
                raise StationError("Un partage attend déjà une décision.", 409)
            if status != "waiting":
                raise StationError("Aucun code de réception valide.", 403)
            packet = data.get("packet")
            if not isinstance(packet, str) or len(packet) > MAX_OFFER_SIZE:
                raise StationError("Le partage reçu est invalide.")
            decryptor, invalid_tag = _crypto()
            try:
                packet = b64decode(packet, validate=True)
                nonce, ciphertext = packet[:NONCE_SIZE], packet[NONCE_SIZE:]
                if not 16 <= len(ciphertext) <= backups.MAX_BACKUP_SIZE + 16:
                    raise ValueError()
                payload = decryptor(_key(self.secret)).decrypt(nonce, ciphertext, _associated_data(target))
            except (ValueError, invalid_tag) as error:
                raise StationError("Code de réception invalide ou partage altéré.", 403) from error
            try:
                summary, backup, appearance = _read_received(json.loads(payload))
            except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
                raise StationError("Le partage reçu est invalide.") from error
            receipt = _receipt(self.secret, target, nonce, ciphertext)
            summary["offerId"] = secrets.token_hex(12)
            self.incoming = summary, backup, appearance
            self.secret = None
            self.deadline = time.monotonic() + LIFETIME
            return {"receipt": receipt}
