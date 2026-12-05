"""AirPlay 2 output for MPD through an isolated OwnTone instance."""

import contextlib
import http.client
import json
import logging
import os
from pathlib import Path
import pwd
import shutil
import socket
import subprocess
import time

from . import APP_NAME


LOG = logging.getLogger(__name__)
HOST = "127.0.0.1"
OUTPUT_NAME = "Audio Station AirPlay 2"
DEFAULT_BINARY = "/usr/local/libexec/audio-station/owntone/sbin/owntone"
BUNDLED_ROOT = Path(__file__).resolve().parent.parent / "libexec" / "owntone"
BUNDLED_BINARY = str(BUNDLED_ROOT / "sbin" / "owntone")


class AirplayOutputError(Exception):
    pass


class AirplayOutput:
    def __init__(self, state, runtime):
        override = os.environ.get("AUDIO_STATION_OWNTONE")
        self.binary = shutil.which(override) if override else shutil.which(DEFAULT_BINARY) or shutil.which(BUNDLED_BINARY)
        self.state = state / "owntone"
        self.runtime = runtime / "owntone"
        self.fifo = self.runtime / "music" / "Audio Station"
        self.process = None
        self.port = None
        self.pending = False
        self.ready = False
        self.error = ""
        self.outputs = []
        self.selected = ()
        self.restart_deadline = 0
        self.next_check = 0

    def mpd_config(self, output_filter=""):
        if not self.binary:
            return ""
        self.fifo.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not self.fifo.exists():
            os.mkfifo(self.fifo, 0o600)
        return (
            'audio_output {\n  type "fifo"\n'
            f'  name "{OUTPUT_NAME}"\n'
            f"  path {json.dumps(str(self.fifo), ensure_ascii=False)}\n"
            f'  format "44100:16:2"\n  mixer_type "software"\n  enabled "no"\n{output_filter}}}\n'
        )

    def request_discovery(self):
        if not self.binary:
            raise AirplayOutputError("Installez OwnTone pour activer les sorties AirPlay 2.")
        self.error = ""
        self.next_check = 0
        if self.process is None:
            self.pending = True

    def _start(self, local_name):
        self.state.mkdir(mode=0o700, exist_ok=True)
        self.fifo.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with socket.socket() as probe:
            probe.bind((HOST, 0))
            self.port = probe.getsockname()[1]
        webroot = self.runtime / "web"
        webroot.mkdir(mode=0o700, exist_ok=True)
        config = self.runtime / "owntone.conf"
        local_name = json.dumps(local_name, ensure_ascii=False)
        config.write_text(
            'general {\n'
            f'  uid = {json.dumps(pwd.getpwuid(os.geteuid()).pw_name)}\n'
            f'  db_path = {json.dumps(str(self.state / "library.db"), ensure_ascii=False)}\n'
            f'  cache_dir = {json.dumps(str(self.state), ensure_ascii=False)}\n'
            f'  logfile = {json.dumps(str(self.runtime / "server.log"), ensure_ascii=False)}\n'
            f'  tcp_bind_address = "{HOST}"\n'
            '  trusted_networks = { "localhost" }\n'
            '  websocket_port = 0\n  speaker_autoselect = false\n}\n'
            f'library {{\n  name = "{APP_NAME}"\n  port = {self.port}\n'
            f'  directories = {{ {json.dumps(str(self.fifo.parent), ensure_ascii=False)} }}\n'
            '  pipe_autostart = true\n  follow_symlinks = false\n}\n'
            'audio { type = "disabled" }\n'
            f'airplay {local_name} {{ exclude = true }}\n',
            encoding="utf-8",
        )
        command = [self.binary, "-f", "-c", str(config), "-P", str(self.runtime / "owntone.pid"),
                   "-w", str(webroot), "--mdns-no-rsp", "--mdns-no-daap", "--mdns-no-cname", "--mdns-no-web"]
        if self.binary == BUNDLED_BINARY:
            command.extend(["-s", str(BUNDLED_ROOT / "lib" / "owntone" / "owntone-sqlext.so")])
        with (self.runtime / "owntone.log").open("wb") as log:
            self.process = subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT)
        self.restart_deadline = time.monotonic() + 12

    def _request(self, path, payload=None):
        connection = http.client.HTTPConnection(HOST, self.port, timeout=5 if payload is not None else 1)
        try:
            if payload is None:
                connection.request("GET", path)
            else:
                connection.request("PUT", path, json.dumps(payload), {"Content-Type": "application/json"})
            reply = connection.getresponse()
            if reply.status == 204:
                return None
            if reply.status != 200:
                raise AirplayOutputError("OwnTone a refusé la commande AirPlay.")
            return json.loads(reply.read(262_144))
        except (OSError, http.client.HTTPException, ValueError) as error:
            raise AirplayOutputError("Le serveur OwnTone ne répond pas.") from error
        finally:
            connection.close()

    def _read_outputs(self, local_names):
        response = self._request("/api/outputs")
        if not isinstance(response, dict) or not isinstance(response.get("outputs"), list):
            raise AirplayOutputError("OwnTone n’a pas renvoyé de liste d’enceintes.")
        local = {name.casefold() for name in local_names if name}
        self.outputs = [
            {"id": row["id"], "name": row["name"], "selected": row.get("selected") is True,
             "needsPin": row.get("needs_auth_key") is True, "hasPassword": row.get("has_password") is True}
            for row in response["outputs"]
            if isinstance(row, dict) and row.get("type") == "AirPlay 2"
            and isinstance(row.get("id"), str) and row["id"].isascii() and row["id"].isdigit()
            and isinstance(row.get("name"), str) and row["name"].casefold() not in local
        ]
        self.outputs.sort(key=lambda row: row["name"].casefold())

    def maintain(self, local_names):
        """Return true if a running sender exits or stops responding."""
        if self.pending:
            self.pending = False
            try:
                self._start(local_names[0])
            except OSError:
                self.error = "Impossible de démarrer OwnTone."
                LOG.exception("Démarrage de la sortie AirPlay 2")
        if self.process is None:
            return False

        now = time.monotonic()
        if self.process.poll() is None:
            if now < self.next_check:
                return False
            try:
                self._read_outputs(local_names)
                if not self.ready:
                    self._request("/api/outputs/set", {"outputs": []})
                    self._read_outputs(local_names)
            except AirplayOutputError:
                if now < self.restart_deadline:
                    self.next_check = now + 1
                    return False
            else:
                self.ready = True
                self.next_check = now + 3
                self.restart_deadline = now + 12
                return False

        self.close()
        self.error = "OwnTone est indisponible. Relancez la recherche des enceintes."
        return True

    def set_outputs(self, ids, local_names):
        if not self.ready:
            raise AirplayOutputError("Attendez que la recherche des enceintes AirPlay 2 démarre.")
        self._read_outputs(local_names)
        available = {row["id"]: row for row in self.outputs}
        if not set(ids).issubset(available):
            raise AirplayOutputError("Une enceinte sélectionnée est indisponible. Actualisez la liste.")
        self._request("/api/outputs/set", {"outputs": ids})
        self._read_outputs(local_names)
        actual = {row["id"] for row in self.outputs if row["selected"]}
        if actual != set(ids):
            raise AirplayOutputError("Une enceinte n’a pas accepté la connexion AirPlay 2.")

    def status(self):
        return {
            "available": self.binary is not None,
            "starting": self.pending or (self.process is not None and not self.ready),
            "ready": self.ready,
            "outputs": self.outputs,
            "selected": list(self.selected),
            "error": self.error,
        }

    def close(self):
        self.pending = False
        self.ready = False
        self.outputs = []
        if self.process is not None:
            if self.process.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    self.process.terminate()
                    try:
                        self.process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        self.process.kill()
                        self.process.wait()
            self.process = None
