"""Advertise and discover MAP Station instances with DNS-SD."""

from ipaddress import ip_address, ip_network
import re
import shutil
import socket
import subprocess
import threading
import uuid

from . import APP_NAME
from .station import StationError, save_json, read_json


SERVICE = "_audio-station._tcp"
LOCAL_NETWORKS = tuple(map(ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
                                        "169.254.0.0/16", "fc00::/7", "fe80::/10")))


def local_address(value):
    try:
        address = ip_address(value)
    except ValueError:
        return False
    address = getattr(address, "ipv4_mapped", None) or address
    return address.is_loopback or any(address in network for network in LOCAL_NETWORKS)


def _unescape(value):
    def character(match):
        code = match[1]
        return bytes((min(int(code), 255),)) if code.isdigit() else code

    data = re.sub(rb'\\([0-9]{3}|["\\])', character, value.encode())
    return data.decode(errors="replace")


class StationDiscovery:
    def __init__(self, state_dir):
        self.lock = threading.Lock()
        self.process = None
        self.name = None
        self.publisher = shutil.which("avahi-publish-service") if state_dir else None
        self.browser = shutil.which("avahi-browse") if state_dir else None
        self.id = None
        if state_dir:
            path = state_dir / "station-id.json"
            self.id = read_json(path).get("id")
            if not isinstance(self.id, str) or not re.fullmatch(r"[a-f0-9]{32}", self.id):
                self.id = uuid.uuid4().hex
                save_json(path, {"id": self.id})

    def announce(self, name, port, version, *, sharing=False):
        if not self.publisher:
            return
        with self.lock:
            if self.process and self.process.poll() is None and self.name == name:
                return
            self._stop()
            try:
                self.process = subprocess.Popen(
                    [self.publisher, "--no-fail", f"{socket.gethostname()[:32]} {self.id[:8]}", SERVICE, str(port),
                     f"id={self.id}", f"room={name}", f"version={version}", f"sharing={int(sharing)}"],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            except OSError:
                self.process = None
            self.name = name

    def _stop(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()

    def close(self):
        with self.lock:
            self._stop()

    def scan(self):
        if not self.browser:
            return []
        try:
            result = subprocess.run([self.browser, "-rtp", SERVICE], timeout=5, check=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as error:
            raise StationError("La détection des stations est indisponible.", 503) from error
        stations = {}
        for line in result.stdout.decode(errors="replace").splitlines():
            fields = line.split(";", 9)
            if len(fields) != 10 or fields[0] != "=" or fields[4] != SERVICE or fields[2] != "IPv4":
                continue
            _, _, _, service, _, domain, host, address, port, records = fields
            txt = dict(item.split("=", 1) for item in re.findall(r'"((?:\\.|[^"\\])*)"', records) if "=" in item)
            identifier = txt.get("id")
            if (domain != "local" or not identifier or identifier == self.id
                    or not re.fullmatch(r"[a-f0-9]{32}", identifier)
                    or not re.fullmatch(r"[0-9]{1,5}", port) or not 1 <= int(port) <= 65535
                    or not local_address(address) or ip_address(address).is_loopback):
                continue
            room = _unescape(txt.get("room") or service)
            version = txt.get("version", "")
            stations[identifier] = {
                "id": identifier, "name": "".join(ch for ch in room if ch.isprintable())[:80] or APP_NAME,
                "address": address, "port": int(port), "version": version[:30] if version.isprintable() else "",
                "hostname": host.lower() if re.fullmatch(r"[a-z0-9-]+\.local", host, re.I) else "",
                "sharing": txt.get("sharing") == "1",
            }
        return sorted(stations.values(), key=lambda station: station["name"].casefold())[:64]
