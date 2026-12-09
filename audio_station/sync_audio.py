"""Run private Snapcast audio streams for a MAP Station group."""

import contextlib
import hmac
from ipaddress import ip_address, ip_network
import json
import os
from pathlib import Path
import re
import secrets
import selectors
import shutil
import socket
import socketserver
import stat
import struct
import subprocess
import tempfile
import threading
import time

OUTPUT_NAME = "MAP Station synchronisée"
LOOPBACK = "127.0.0.1"
FORMAT = "48000:16:2"
BUNDLED = Path(__file__).resolve().parent.parent / "libexec" / "snapcast"
CLIENT_ID = re.compile(r"[a-zA-Z0-9._-]{1,64}")
KEY = re.compile(r"[a-f0-9]{64}")
HANDSHAKE_TIMEOUT = 3
MAX_CLIENTS = 24
MAX_RPC_RESPONSE = 128 * 1024
PRIVATE_IPV4 = tuple(map(ip_network, ('127.0.0.0/8', '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))
# Snapstream's 26-byte little-endian header ends in the payload length.
HEADER = struct.Struct("<HHHiiiiI")
CLIENT_MESSAGES = (4, 7)  # Time and ClientInfo after Hello.


class SyncAudioError(Exception):
    pass


def private_ipv4(value):
    if not isinstance(value, str):
        return False
    try:
        address = ip_address(value)
    except ValueError:
        return False
    return address.version == 4 and any(address in network for network in PRIVATE_IPV4)


def receiver_key(group_key, client_id):
    """Derive a distinct capability for this receiver without exposing the group key."""
    if not isinstance(client_id, str) or not CLIENT_ID.fullmatch(client_id):
        raise SyncAudioError("Identifiant de pièce invalide.")
    return hmac.digest(bytes.fromhex(group_key), client_id.encode("ascii"), "sha256").hex()


def _receive(connection, size, deadline):
    data = bytearray()
    while len(data) < size:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        connection.settimeout(remaining)
        block = connection.recv(size - len(data))
        if not block:
            raise ConnectionError
        data.extend(block)
    return bytes(data)


def _receiver_id(connection, group_key, deadline):
    nonce = secrets.token_bytes(32)
    connection.sendall(nonce)
    size = _receive(connection, 1, deadline)[0]
    if not 1 <= size <= 64:
        raise ConnectionError
    identity = _receive(connection, size, deadline).decode("ascii")
    proof = _receive(connection, 32, deadline)
    expected = hmac.digest(bytes.fromhex(receiver_key(group_key, identity)), nonce, "sha256")
    if not hmac.compare_digest(proof, expected):
        raise ConnectionError
    return identity


def _check_hello(connection, identity, deadline):
    header = _receive(connection, HEADER.size, deadline)
    kind, *_, length = HEADER.unpack(header)
    if kind != 5 or not 4 < length <= 4096:
        raise ConnectionError
    payload = _receive(connection, length, deadline)
    hello = json.loads(payload[4:])
    if (struct.unpack_from("<I", payload)[0] != length - 4 or not isinstance(hello, dict)
            or hello.get("ID") != identity or hello.get("Instance", 1) != 1):
        raise ConnectionError
    return header + payload


def _client_frame(connection):
    # A receiver may send time and volume feedback. Its identity stays fixed after Hello.
    deadline = time.monotonic() + HANDSHAKE_TIMEOUT
    header = _receive(connection, HEADER.size, deadline)
    kind, *_, length = HEADER.unpack(header)
    if kind not in CLIENT_MESSAGES or length > 4096:
        raise ConnectionError
    return header + _receive(connection, length, deadline)


def _transfer(first, second, stopped, read_client=None):
    first.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    second.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    with selectors.DefaultSelector() as selector:
        selector.register(first, selectors.EVENT_READ, second)
        selector.register(second, selectors.EVENT_READ, first)
        while not stopped.is_set():
            for event, _ in selector.select(0.5):
                source = event.fileobj
                source.settimeout(HANDSHAKE_TIMEOUT)
                block = read_client(source) if read_client and source is first else source.recv(65536)
                if not block:
                    return
                event.data.settimeout(HANDSHAKE_TIMEOUT)
                event.data.sendall(block)


class _RelayHandler(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            self.request.settimeout(HANDSHAKE_TIMEOUT)
            with self.server.dial(self.request) as upstream:
                _transfer(self.request, upstream, self.server.stopped, self.server.read_client)
        except (OSError, ValueError, RecursionError, SyncAudioError):
            # The receiver reconnects automatically. Unauthenticated handshakes remain silent.
            return


class _Relay(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def __init__(self, address, dial, *, read_client=None):
        self.stopped = threading.Event()
        self.slots = threading.BoundedSemaphore(MAX_CLIENTS)
        self.dial = dial
        self.read_client = read_client
        super().__init__((address, 0), _RelayHandler)
        self.thread = threading.Thread(target=self.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True)
        self.thread.start()

    @property
    def port(self):
        return self.server_address[1]

    def process_request(self, request, address):
        if not private_ipv4(address[0]) or not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()

    def close(self):
        self.stopped.set()
        self.shutdown()
        self.server_close()


def _binary(name):
    return shutil.which(str(BUNDLED / name)) or shutil.which(name)


def _running(process):
    return process is not None and process.poll() is None


def _stop(process):
    if not _running(process):
        return
    with contextlib.suppress(ProcessLookupError):
        process.terminate()
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired:
        with contextlib.suppress(ProcessLookupError):
            process.kill()
        process.wait()


class SyncAudio:
    """Own the loopback Snapcast processes and authenticated LAN connection."""

    def __init__(self, runtime):
        self.runtime = runtime / "sync"
        self.fifo = self.runtime / "audio.pcm"
        self.snapserver = _binary("snapserver")
        self.snapclient = _binary("snapclient")
        self.server = self.client = None
        self.sender = self.receiver = None
        self.control_port = None
        self.datadir = None

    @property
    def can_host(self):
        return self.snapserver is not None

    @property
    def can_receive(self):
        return self.snapclient is not None

    @property
    def server_running(self):
        return _running(self.server) and self.sender is not None and self.sender.thread.is_alive()

    @property
    def client_running(self):
        return _running(self.client) and self.receiver is not None and self.receiver.thread.is_alive()

    def _prepare_fifo(self):
        self.runtime.mkdir(mode=0o700, exist_ok=True)
        try:
            os.mkfifo(self.fifo, 0o600)
        except FileExistsError:
            if not stat.S_ISFIFO(self.fifo.lstat().st_mode):
                raise SyncAudioError("Le flux audio synchronisé n’est pas disponible.")

    def mpd_config(self, output_filter=""):
        if not self.can_host:
            return ""
        self._prepare_fifo()
        return (
            'audio_output {\n  type "fifo"\n'
            f'  name "{OUTPUT_NAME}"\n'
            f"  path {json.dumps(str(self.fifo), ensure_ascii=False)}\n"
            f'  format "{FORMAT}"\n  mixer_type "none"\n  enabled "no"\n{output_filter}}}\n'
        )

    def _start_process(self, command, name, env=None):
        with (self.runtime / f"{name}.log").open("wb") as log:
            return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=env)

    def _server_config(self, stream_port, control_port):
        result = subprocess.run([self.snapserver, "-hh"], capture_output=True, timeout=3, check=False)
        options = result.stdout + result.stderr
        if b"tcp-control.bind_to_address" in options and b"tcp-streaming.bind_to_address" in options:
            control, stream = "tcp-control", "tcp-streaming"
        elif b"tcp.bind_to_address" in options and b"stream.bind_to_address" in options:
            control, stream = "tcp", "stream"
        else:
            raise SyncAudioError("La version de Snapserver ne permet pas de limiter les adresses d’écoute.")
        buffer = (
            f"[server]\ndatadir = {self.datadir}\n"
            f"[stream]\nsource = pipe://{self.fifo}?name=MAP-Station&mode=read\n"
            f"sampleformat = {FORMAT}\ncodec = flac\nbuffer = 1000\n"
            f"[{control}]\nenabled = true\nbind_to_address = {LOOPBACK}\nport = {control_port}\n"
            "[http]\nenabled = false\n"
        )
        if stream == "stream":
            # This version keeps the streaming listener under the source settings.
            buffer = buffer.replace("[stream]\n", f"[stream]\nbind_to_address = {LOOPBACK}\nport = {stream_port}\n", 1)
        else:
            buffer += f"[{stream}]\nbind_to_address = {LOOPBACK}\nport = {stream_port}\n"
        if b"streaming_client.initial_volume" in options:
            buffer += "[streaming_client]\ninitial_volume = 0\n"
        if b"http.ssl_enabled" in options:
            buffer = buffer.replace("[http]\n", "[http]\nssl_enabled = false\n", 1)
        return buffer

    def _rpc(self, method, params=None):
        if not _running(self.server) or self.control_port is None:
            raise SyncAudioError("Le moteur de synchronisation est arrêté.")
        request = {"jsonrpc": "2.0", "id": 1, "method": method}
        if params is not None:
            request["params"] = params
        try:
            with socket.create_connection((LOOPBACK, self.control_port), timeout=1) as connection:
                connection.sendall(json.dumps(request).encode() + b"\n")
                with connection.makefile("rb") as stream:
                    for _ in range(8):
                        response = json.loads(stream.readline(MAX_RPC_RESPONSE))
                        if response.get("id") == 1 and isinstance(response.get("result"), dict):
                            return response["result"]
                        if response.get("id") == 1:
                            break
        except (OSError, ValueError, AttributeError) as error:
            raise SyncAudioError("Le moteur de synchronisation ne répond pas.") from error
        raise SyncAudioError("Le moteur de synchronisation a refusé la commande.")

    def _wait_server(self):
        deadline = time.monotonic() + 4
        while _running(self.server) and time.monotonic() < deadline:
            try:
                self._rpc("Server.GetStatus")
                return
            except SyncAudioError:
                time.sleep(0.05)
        raise SyncAudioError("Le serveur Snapcast n’a pas démarré.")

    def start_server(self, bind):
        if not self.can_host:
            raise SyncAudioError("Snapserver est indisponible sur cette station.")
        if not private_ipv4(bind):
            raise SyncAudioError("L’adresse locale de diffusion est invalide.")
        self.stop_server()
        try:
            self._prepare_fifo()
            self.datadir = Path(tempfile.mkdtemp(prefix="server-", dir=self.runtime))
            with socket.socket() as stream_socket, socket.socket() as control_socket:
                stream_socket.bind((LOOPBACK, 0))
                control_socket.bind((LOOPBACK, 0))
                stream_port = stream_socket.getsockname()[1]
                self.control_port = control_socket.getsockname()[1]
            config = self.datadir / "snapserver.conf"
            config.write_text(self._server_config(stream_port, self.control_port), encoding="utf-8")
            # Snapserver 0.31 publishes loopback addresses through Avahi by default.
            env = {**os.environ, "DBUS_SYSTEM_BUS_ADDRESS": f"unix:path={self.runtime / 'no-avahi-bus'}"}
            self.server = self._start_process([self.snapserver, "-c", str(config)], "server", env)
            self._wait_server()
            group_key = secrets.token_hex(32)

            def accept_receiver(client):
                deadline = time.monotonic() + HANDSHAKE_TIMEOUT
                identity = _receiver_id(client, group_key, deadline)
                hello = _check_hello(client, identity, deadline)
                upstream = socket.create_connection((LOOPBACK, stream_port), timeout=HANDSHAKE_TIMEOUT)
                try:
                    upstream.sendall(hello)
                except OSError:
                    upstream.close()
                    raise
                return upstream

            self.sender = _Relay(bind, accept_receiver, read_client=_client_frame)
            return self.sender.port, group_key
        except (OSError, subprocess.SubprocessError) as error:
            self.stop_server()
            raise SyncAudioError("Impossible de démarrer la diffusion synchronisée.") from error
        except SyncAudioError:
            self.stop_server()
            raise

    def start_client(self, host, port, stream_key, client_id, backend, device):
        if not self.can_receive or backend not in ("alsa", "pulse"):
            raise SyncAudioError("La sortie audio de cette pièce ne prend pas en charge Snapclient.")
        if (not private_ipv4(host) or type(port) is not int or not 1 <= port <= 65535
                or not isinstance(stream_key, str) or not KEY.fullmatch(stream_key)
                or not isinstance(client_id, str) or not CLIENT_ID.fullmatch(client_id)):
            raise SyncAudioError("La connexion de cette pièce est invalide.")

        def dial_sender(_):
            destination = socket.create_connection((host, port), timeout=HANDSHAKE_TIMEOUT)
            try:
                nonce = _receive(destination, 32, time.monotonic() + HANDSHAKE_TIMEOUT)
                identity = client_id.encode("ascii")
                proof = hmac.digest(bytes.fromhex(stream_key), nonce, "sha256")
                destination.sendall(bytes((len(identity),)) + identity + proof)
                return destination
            except OSError:
                destination.close()
                raise

        self.stop_client()
        try:
            self.runtime.mkdir(mode=0o700, exist_ok=True)
            self.receiver = _Relay(LOOPBACK, dial_sender)
            command = [self.snapclient, f"--host={LOOPBACK}", f"--port={self.receiver.port}",
                       f"--hostID={client_id}", f"--player={backend}", f"--soundcard={device}", "--mixer=software"]
            self.client = self._start_process(command, "client")
        except OSError as error:
            self.stop_client()
            raise SyncAudioError("Impossible de démarrer le récepteur synchronisé.") from error

    def connected(self, client_id):
        try:
            status = self._rpc("Client.GetStatus", {"id": client_id})
            return status.get("client", {}).get("connected") is True
        except SyncAudioError:
            return False

    def set_volume(self, client_id, percent):
        if type(percent) is not int or not 0 <= percent <= 100:
            raise SyncAudioError("Le volume doit être compris entre 0 et 100.")
        self._rpc("Client.SetVolume", {"id": client_id, "volume": {"muted": False, "percent": percent}})

    def stop_client(self):
        _stop(self.client)
        self.client = None
        if self.receiver is not None:
            self.receiver.close()
            self.receiver = None

    def stop_server(self):
        if self.sender is not None:
            self.sender.close()
            self.sender = None
        _stop(self.server)
        self.server = None
        self.control_port = None
        if self.datadir is not None:
            shutil.rmtree(self.datadir, ignore_errors=True)
            self.datadir = None

    def close(self):
        self.stop_client()
        self.stop_server()
