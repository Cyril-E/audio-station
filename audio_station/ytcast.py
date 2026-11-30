"""Run the optional YouTube DIAL receiver against its own MPD instance."""

import contextlib
from http.client import HTTPConnection, HTTPException
import json
import logging
import os
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path

from .mpd import Mpd, MpdError


DEFAULT_BINARY = "/usr/local/libexec/audio-station/ytcast-open"
LOG = logging.getLogger(__name__)
HOST = "127.0.0.1"
DIAL_PORT = 8008
STARTUP_TIMEOUT = 35


class YtcastError(Exception):
    pass


def _terminate(process):
    if process is not None and process.poll() is None:
        with contextlib.suppress(ProcessLookupError):
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def _dial_ready():
    connection = HTTPConnection(HOST, DIAL_PORT, timeout=0.3)
    try:
        connection.request("GET", "/ssdp/device-desc.xml")
        response = connection.getresponse()
        return response.status == 200 and b"<manufacturer>ytcast-lite</manufacturer>" in response.read(8192)
    except (OSError, HTTPException):
        return False
    finally:
        connection.close()


class YtcastReceiver:
    def __init__(self, state, runtime, mpd_binary):
        self.state = state / "ytcast-open"
        self.runtime = runtime
        self.mpd_binary = mpd_binary
        self.pending = self.receiver = self.player = self.workspace = None
        self.ready = False
        self.error = ""
        self.name = None
        self.deadline = 0

    @property
    def active(self):
        return self.pending is not None or self.receiver is not None

    @staticmethod
    def _binary():
        return shutil.which(os.environ.get("AUDIO_STATION_YTCAST", DEFAULT_BINARY))

    def status(self, name):
        return {"available": bool(self.mpd_binary and self._binary()), "active": self.active,
                "ready": self.ready, "name": self.name if self.active else name, "error": self.error}

    def schedule(self, name):
        binary = self._binary()
        if not binary or not self.mpd_binary:
            raise YtcastError("Installez le récepteur ytcast-open sur cette station.")
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("0.0.0.0", DIAL_PORT))
            except OSError as cause:
                raise YtcastError(f"Le port {DIAL_PORT} est déjà utilisé sur cette station.") from cause
        self.error = ""
        self.name = name
        self.pending = binary

    def start(self, output_config, volume):
        binary = self.pending
        self.pending = None
        try:
            self.workspace = tempfile.TemporaryDirectory(prefix="yt-", dir=self.runtime)
            temporary = Path(self.workspace.name)
            music = temporary / "music"
            music.mkdir()
            self.state.mkdir(mode=0o700, exist_ok=True)
            with socket.socket() as probe:
                probe.bind((HOST, 0))
                port = probe.getsockname()[1]
            config = temporary / "mpd.conf"
            config.write_text(
                f"music_directory {json.dumps(str(music), ensure_ascii=False)}\n"
                'database {\n  plugin "simple"\n'
                f'  path {json.dumps(str(temporary / "mpd.db"), ensure_ascii=False)}\n}}\n'
                f'bind_to_address "{HOST}"\nport "{port}"\n'
                'zeroconf_enabled "no"\n'
                f"{output_config}", encoding="utf-8",
            )
            self.player = subprocess.Popen([self.mpd_binary, "--no-daemon", "--stderr", str(config)],
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            deadline = time.monotonic() + 8
            while True:
                try:
                    with Mpd((HOST, port)) as mpd:
                        if volume >= 0:
                            mpd.command("setvol", volume)
                    break
                except (MpdError, OSError):
                    if self.player.poll() is not None or time.monotonic() >= deadline:
                        raise
                    time.sleep(0.05)
            env = {**os.environ, "DEVICE_NAME": self.name, "MPD_HOST": HOST, "MPD_PORT": str(port),
                   "XDG_CONFIG_HOME": str(self.state), "YTM_COOKIES": str(temporary / "unused")}
            env.pop("YTCAST_DUMP_STREAM", None)
            self.receiver = subprocess.Popen([binary], cwd=temporary, env=env,
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (MpdError, OSError) as cause:
            self.stop()
            raise YtcastError("Impossible de démarrer le lecteur YouTube.") from cause
        self.deadline = time.monotonic() + STARTUP_TIMEOUT

    def maintain(self):
        if self.receiver is None:
            return False
        receiver_status, player_status = self.receiver.poll(), self.player.poll()
        exited = receiver_status is not None or player_status is not None
        if not exited and not self.ready:
            self.ready = _dial_ready()
        if not exited and (self.ready or time.monotonic() < self.deadline):
            return False
        LOG.warning("Arrêt inattendu du mode YouTube Cast (ytcast-open=%s, MPD=%s).", receiver_status, player_status)
        self.stop()
        self.error = "Le récepteur YouTube s’est arrêté ou n’a pas pu démarrer. Vérifiez la connexion Internet et réessayez."
        return True

    def stop(self):
        _terminate(self.receiver)
        _terminate(self.player)
        self.pending = self.receiver = self.player = None
        if self.workspace is not None:
            self.workspace.cleanup()
            self.workspace = None
        self.ready = False
        self.name = None
