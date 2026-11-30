"""Experimental Matter Casting client for public radio streams."""

import contextlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time

from .discovery import _unescape, local_address
from .station import StationError


SERVICE = "_matterd._udp"
BINARY = "/usr/local/libexec/audio-station/matter-casting"
BUNDLED_BINARY = Path(__file__).resolve().parent.parent / "libexec" / "matter-casting"
INSTANCE = re.compile(r"[0-9A-Fa-f]{16}")
TXT = re.compile(r'"((?:\\.|[^"\\])*)"')
ERRORS = {
    "receiver-unavailable": "Le moteur Matter ne trouve plus ce récepteur. Relancez la détection.",
    "no-content-app": "Le récepteur ne propose aucune application de lecture compatible avec ce client.",
    "commissioning-failed": "Le récepteur a interrompu l’association Matter Casting.",
    "playback-rejected": "Le récepteur Matter a refusé la commande de lecture.",
}


def discover_receivers(browser):
    if not browser:
        raise StationError("La détection Matter nécessite Avahi sur le Pi.", 503)
    try:
        result = subprocess.run([browser, "-rtp", SERVICE], check=True, timeout=5,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors="replace")
    except (OSError, subprocess.SubprocessError) as error:
        raise StationError("La détection des récepteurs Matter est indisponible.", 503) from error
    receivers = {}
    for line in result.stdout.splitlines():
        fields = line.split(";", 9)
        if len(fields) != 10 or fields[0] != "=":
            continue
        _, _, _, instance, service, domain, _, address, _, raw_txt = fields
        if service != SERVICE or domain != "local" or not INSTANCE.fullmatch(instance) or not local_address(address):
            continue
        attributes = dict(item.split("=", 1) for item in TXT.findall(raw_txt) if "=" in item)
        if attributes.get("DT") != "35":
            continue
        name = " ".join(_unescape(attributes.get("DN", "")).split())[:80]
        receivers[instance] = {"id": instance, "name": name or "Récepteur Matter",
                               "codeSupported": attributes.get("CP") == "1"}
    return sorted(receivers.values(), key=lambda receiver: receiver["name"].casefold())[:32]


class MatterCasting:
    def __init__(self, state):
        self.directory = state / "matter-casting" if state else None
        self.binary = None
        if state:
            override = os.environ.get("AUDIO_STATION_MATTER_CASTING")
            self.binary = shutil.which(override) if override else shutil.which(BINARY) or shutil.which(str(BUNDLED_BINARY))
        self.browser = shutil.which("avahi-browse") if state else None
        self.lock = threading.Lock()
        self.process = None
        self.ready = False
        self.deadline = 0
        self.pending = ""
        self.pin_length = None
        self.devices = []
        self.target = None
        self.connected = None
        self.title = None
        self.queued_title = None
        self.error = ""

    def _start(self):
        self.directory.mkdir(exist_ok=True, mode=0o700)
        reader, writer = os.pipe()
        try:
            env = {**os.environ, "AUDIO_STATION_MATTER_REPLY_FD": str(writer),
                   "AUDIO_STATION_MATTER_STORAGE": str(self.directory / "casting.ini")}
            self.process = subprocess.Popen([self.binary], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                            stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                            pass_fds=(writer,), env=env)
        except OSError:
            os.close(reader)
            raise
        finally:
            os.close(writer)
        self.deadline = time.monotonic() + 15
        threading.Thread(target=self._read, args=(self.process, reader), daemon=True).start()

    def _close(self):
        process, self.process = self.process, None
        self.ready = False
        self.pending = ""
        self.pin_length = None
        self.target = self.connected = None
        self.title = self.queued_title = None
        if process:
            with contextlib.suppress(OSError):
                process.stdin.close()
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()

    def close(self):
        with self.lock:
            self._close()

    def _read(self, process, fd):
        with os.fdopen(fd, encoding="utf-8", errors="replace") as incoming:
            for line in incoming:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                with self.lock:
                    if process is self.process and isinstance(event, dict):
                        self._event(event)
        with self.lock:
            if process is self.process:
                self._close()
                self.error = "Le moteur Matter Casting s’est arrêté. Relancez la détection."

    def _event(self, event):
        name = event.get("event")
        pending = self.pending
        if name == "ready":
            self.ready = True
        elif name == "pin-required" and pending == "connect":
            length = event.get("pinLength")
            self.pin_length = length if type(length) is int and 1 <= length <= 8 else None
            self.pending = "pin"
        elif name == "connected" and pending in ("connect", "pin"):
            self.connected = self.target
            self.pending = ""
        elif name == "cancelled" and pending == "cancel":
            self.pending = ""
        elif name == "launched" and pending == "launch":
            self.title = self.queued_title
            self.pending = ""
        elif name == "stopped" and pending == "stop":
            self.title = None
            self.pending = ""
        elif (name == "connect-error" and pending in ("connect", "pin")) or (
                name == "launch-error" and pending == "launch") or (name == "stop-error" and pending == "stop"):
            self.error = ERRORS.get(event.get("reason"), "La commande Matter Casting a échoué.")
            self.pending = ""

    def _send(self, action, timeout, **values):
        if not self.ready:
            raise StationError("Détectez les récepteurs pour démarrer le moteur Matter Casting.", 409)
        try:
            self.process.stdin.write(json.dumps({"action": action, **values}) + "\n")
            self.process.stdin.flush()
        except OSError as error:
            self._close()
            raise StationError("Le moteur Matter Casting ne répond pas.", 503) from error
        self.pending = "connect" if action == "pin" else action
        self.deadline = time.monotonic() + timeout
        self.error = ""

    def status(self):
        with self.lock:
            if self.process and (self.pending or not self.ready) and time.monotonic() > self.deadline:
                awaiting_pin = self.pending == "pin"
                self._close()
                self.error = ("Le délai de saisie du code Matter a expiré. Relancez la détection." if awaiting_pin
                              else "Le récepteur Matter n’a pas répondu à temps. Relancez la détection.")
            return {"discoverable": self.browser is not None, "available": self.binary is not None,
                    "ready": self.ready, "starting": bool(self.process and not self.ready),
                    "devices": self.devices, "connected": self.connected, "pending": self.pending,
                    "pinLength": self.pin_length if self.pending == "pin" else None,
                    "title": self.title, "error": self.error}

    def action(self, data):
        action = data.get("action")
        if action == "discover":
            devices = discover_receivers(self.browser)
            with self.lock:
                self.devices = devices
                self.error = ""
                if self.binary and self.process is None:
                    try:
                        self._start()
                    except OSError as error:
                        raise StationError("Impossible de démarrer le moteur Matter Casting.", 503) from error
            return
        with self.lock:
            if action == "pin" and self.pending == "pin":
                pin = data.get("pin")
                if (not isinstance(pin, str) or not re.fullmatch(r"[0-9]{1,8}", pin)
                        or (self.pin_length and len(pin) != self.pin_length) or not 1 <= int(pin) <= 99_999_998):
                    digits = f" à {self.pin_length} chiffres" if self.pin_length else " numérique"
                    raise StationError(f"Saisissez le code{digits} du récepteur Matter.")
                self._send("pin", 60, pin=int(pin))
                return
            if action == "cancel" and self.pending in ("connect", "pin"):
                self._send("cancel", 6)
                return
            if self.pending:
                raise StationError("Une commande Matter Casting est en cours.", 409)
            if action == "connect":
                target = next((item for item in self.devices if item["id"] == data.get("id")), None)
                if not target or not target["codeSupported"]:
                    raise StationError("Choisissez un récepteur Matter qui affiche un code d’association.", 409)
                if self.title:
                    raise StationError("Arrêtez la radio Matter avant de changer de destination.", 409)
                self._send("connect", 120, id=target["id"])
                self.target = target
                self.connected = None
            elif action == "stop" and self.title and self.connected["id"] == data.get("id"):
                self._send("stop", 25)
            else:
                raise StationError("Commande Matter Casting indisponible.", 409)

    def launch(self, entry, identifier):
        with self.lock:
            if not self.connected or self.connected["id"] != identifier or self.pending:
                raise StationError("Associez un récepteur Matter disponible avant de diffuser.", 409)
            self._send("launch", 25, url=entry["media"], title=entry["title"])
            self.queued_title = entry["title"]
