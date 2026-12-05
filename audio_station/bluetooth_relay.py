"""Use a host Bluetooth receiver from an isolated Linux container."""

import argparse
import contextlib
import json
import logging
import os
from pathlib import Path
import re
import signal
import socket
import struct
import time

from .bluetooth import BluetoothError, BluetoothReceiver


LOG = logging.getLogger(__name__)
MAX_MESSAGE = 4096
MAX_RESPONSE = 512 * 1024
IDLE_TIMEOUT = 30


def _read(stream, limit=MAX_MESSAGE):
    line = stream.readline(limit + 1)
    if not line.endswith(b"\n") or len(line) > limit:
        raise ValueError("Message Bluetooth invalide.")
    data = json.loads(line)
    if not isinstance(data, dict):
        raise ValueError("Message Bluetooth invalide.")
    return data


def _send(stream, data):
    stream.write(json.dumps(data).encode("ascii") + b"\n")
    stream.flush()


class BluetoothRelay:
    def __init__(self, device, path):
        self.device = device
        self.path = path

    def _call(self, action, field="status", **data):
        try:
            with socket.socket(socket.AF_UNIX) as connection:
                connection.settimeout(12 if action != "status" else 1)
                connection.connect(self.path)
                with connection.makefile("rwb") as stream:
                    _send(stream, {"action": action, "device": self.device, **data})
                    result = _read(stream, MAX_RESPONSE)
        except (OSError, ValueError, RecursionError) as error:
            raise BluetoothError("Le relais Bluetooth de l’hôte est indisponible.") from error
        if field not in result:
            raise BluetoothError(result.get("error", "Réponse du relais Bluetooth invalide."))
        return result[field]

    def status(self):
        try:
            return self._call("status")
        except BluetoothError as error:
            return {"available": False, "active": False, "pairing": False, "name": "", "error": str(error)}

    def start(self, name):
        self._call("start", name=name)

    def pair(self):
        self._call("pair")

    def stop(self):
        self._call("stop")

    def devices(self, *, forget=None):
        return self._call("devices", field="devices", forget=forget)


def _dispatch(receiver, outputs, data):
    action, device = data.get("action"), data.get("device")
    if action == "devices":
        return {"devices": receiver.devices(forget=data.get("forget"))}
    supported = isinstance(device, str) and device in outputs
    if action == "stop":
        receiver.stop()
    elif action == "start" and supported:
        name = data.get("name")
        if not isinstance(name, str) or not name.isprintable() or not 1 <= len(name.strip().encode()) <= 248:
            raise BluetoothError("Nom Bluetooth invalide.")
        if device != receiver.device:
            receiver.stop()
            receiver.device = device
        receiver.start(name.strip())
    elif action == "pair" and supported and device == receiver.device:
        receiver.pair()
    elif action != "status":
        raise BluetoothError("Cette commande ou sortie audio n’est pas disponible pour le relais Bluetooth.")

    status = receiver.status()
    if not supported:
        status.update(available=False, error="Le relais Bluetooth ne dessert pas cette sortie audio.")
    return {"status": status}


def _handle(connection, receiver, uid, outputs):
    credentials = connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    _, peer_uid, _ = struct.unpack("3i", credentials)
    if uid != peer_uid:
        return False
    connection.settimeout(2)
    try:
        with connection.makefile("rwb") as stream:
            try:
                result = _dispatch(receiver, outputs, _read(stream))
            except (ValueError, RecursionError) as error:
                _send(stream, {"error": str(error) if isinstance(error, BluetoothError) else "Commande Bluetooth invalide."})
                return False
            _send(stream, result)
            return True
    except OSError:
        return False


def serve(path, uid, adapter, outputs):
    receiver = BluetoothReceiver(outputs[0], enabled=True, adapter=adapter)
    stop = False

    def stop_on_signal(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, stop_on_signal)
    signal.signal(signal.SIGINT, stop_on_signal)
    if path.is_socket():
        path.unlink()
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(path))
        try:
            path.chmod(0o600)
            os.chown(path, uid, -1)
            listener.listen(4)
            listener.settimeout(1)
            last_contact = time.monotonic()
            while not stop:
                try:
                    connection, _ = listener.accept()
                except TimeoutError:
                    if receiver.status()["active"] and time.monotonic() - last_contact >= IDLE_TIMEOUT:
                        receiver.stop()
                    continue
                with connection:
                    if _handle(connection, receiver, uid, outputs):
                        last_contact = time.monotonic()
        finally:
            path.unlink(missing_ok=True)
            with contextlib.suppress(BluetoothError):
                receiver.stop()


def main():
    parser = argparse.ArgumentParser(description="Relais Bluetooth de MAP Station pour un conteneur Linux")
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--uid", type=int, required=True)
    parser.add_argument("--adapter", required=True)
    parser.add_argument("outputs", nargs="+")
    args = parser.parse_args()
    if args.uid <= 0 or not re.fullmatch(r"hci[0-9]+|(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", args.adapter):
        parser.error("L’UID hôte et l’adaptateur Bluetooth doivent être indiqués.")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    serve(args.socket, args.uid, args.adapter, args.outputs)


if __name__ == "__main__":
    main()
