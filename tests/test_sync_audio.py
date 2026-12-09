import concurrent.futures
import hmac
import json
from pathlib import Path
import socket
import struct
from types import SimpleNamespace
import tempfile
import time
import unittest
from unittest.mock import patch

from audio_station.sync_audio import HEADER, SyncAudio, SyncAudioError, _check_hello, _client_frame, _receive, _receiver_id, receiver_key


class SyncAudioTests(unittest.TestCase):
    def test_fifo_is_disabled_and_independent_from_player_volume(self):
        with tempfile.TemporaryDirectory() as temporary:
            engine = SyncAudio(Path(temporary))
            engine.snapserver = "/opt/test/snapserver"
            config = engine.mpd_config('  filters "eq"\n')
            self.assertTrue(engine.fifo.is_fifo())
            self.assertIn('format "48000:16:2"', config)
            self.assertIn('enabled "no"', config)
            self.assertIn('mixer_type "none"', config)
            self.assertIn('filters "eq"', config)

    def test_server_config_limits_both_native_ports_to_loopback(self):
        choices = (
            (b"--tcp.bind_to_address --stream.bind_to_address", "tcp", "stream"),
            (b"--tcp-control.bind_to_address --tcp-streaming.bind_to_address", "tcp-control", "tcp-streaming"),
        )
        for options, control, stream in choices:
            with self.subTest(control=control), patch(
                "audio_station.sync_audio.subprocess.run",
                return_value=SimpleNamespace(stdout=options, stderr=b""),
            ):
                engine = SyncAudio(Path("/tmp/example"))
                config = engine._server_config(19234, 19235)
                self.assertIn(f"[{control}]\nenabled = true\nbind_to_address = 127.0.0.1\nport = 19235", config)
                self.assertIn(f"[{stream}]\nbind_to_address = 127.0.0.1\nport = 19234", config)
                self.assertIn("[http]\nenabled = false", config)
        with patch("audio_station.sync_audio.subprocess.run", return_value=SimpleNamespace(stdout=b"", stderr=b"")):
            with self.assertRaises(SyncAudioError):
                engine._server_config(19234, 19235)

    def test_receiver_can_only_authenticate_for_its_assigned_id(self):
        group = bytes(range(32)).hex()
        kitchen = receiver_key(group, "kitchen")
        self.assertNotEqual(kitchen, receiver_key(group, "bedroom"))
        for provided_id in ("kitchen", "bedroom"):
            sender, receiver = socket.socketpair()
            with sender, receiver, concurrent.futures.ThreadPoolExecutor(max_workers=1) as work:
                deadline = time.monotonic() + 2
                received = work.submit(_receiver_id, receiver, group, deadline)
                nonce = _receive(sender, 32, deadline)
                identity = provided_id.encode()
                proof = hmac.digest(bytes.fromhex(kitchen), nonce, "sha256")
                sender.sendall(bytes((len(identity),)) + identity + proof)
                if provided_id == "kitchen":
                    self.assertEqual(received.result(), "kitchen")
                else:
                    with self.assertRaises(ConnectionError):
                        received.result()

    def test_snapcast_receiver_cannot_send_another_rooms_hello(self):
        sender, receiver = socket.socketpair()
        payload = json.dumps({"ID": "bedroom", "Instance": 1}).encode()
        with sender, receiver:
            sender.sendall(HEADER.pack(5, 0, 0, 0, 0, 0, 0, 4 + len(payload)) + struct.pack("<I", len(payload)) + payload)
            with self.assertRaises(ConnectionError):
                _check_hello(receiver, "kitchen", time.monotonic() + 1)

    def test_snapcast_receiver_cannot_replace_its_hello_after_authentication(self):
        sender, receiver = socket.socketpair()
        with sender, receiver:
            sender.sendall(HEADER.pack(5, 0, 0, 0, 0, 0, 0, 0))
            with self.assertRaises(ConnectionError):
                _client_frame(receiver)
