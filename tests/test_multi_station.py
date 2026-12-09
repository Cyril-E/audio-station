import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from audio_station.demo import DemoStation
from audio_station.multi_station import MultiStation, _resolve_station, station_origin
from audio_station.player_api import PlayerApi
from audio_station.station import StationError


TOKEN = f"as_{'1' * 24}.{'a' * 43}"
PEER = {"name": "Chambre", "playback": "paused", "controllable": True}
ROOM = "chambre-demo.local"


class MultiStationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.state = Path(temporary.name)
        self.player = PlayerApi(DemoStation("Salle de bain"), self.state, "1.14.0")
        self.master = MultiStation(self.player, self.state)

    def enroll(self):
        self.master.configure({"action": "enable", "enabled": True})
        with patch("audio_station.multi_station._remote_player", return_value=PEER):
            return self.master.configure({"action": "save", "address": ROOM, "token": TOKEN})

    def test_enable_is_per_station_and_local_uses_the_existing_player(self):
        with self.assertRaises(StationError):
            self.master.list()
        self.master.configure({"action": "enable", "enabled": True})
        self.assertEqual(self.master.list()["stations"][0]["id"], "local")
        self.assertEqual(self.master.command("local", {"command": "volume", "value": 20})["player"]["volume"], 20)
        self.assertEqual(self.master.command("local", {"command": "play"})["player"]["playback"], "playing")
        self.assertEqual(self.master.command("local", {"command": "pause"})["player"]["playback"], "paused")
        self.assertTrue(MultiStation(self.player, self.state).enabled)

    def test_registry_persists_without_exposing_tokens_to_the_dashboard(self):
        configured = self.enroll()
        stored = MultiStation(self.player, self.state)
        self.assertEqual(configured, stored.list())
        _, peer = configured["stations"]
        self.assertEqual(peer["origin"], f"http://{ROOM}:8080")
        self.assertNotIn(TOKEN, str(configured))
        if os.name == "posix":
            self.assertEqual(stored.path.stat().st_mode & 0o777, 0o600)
        stored.configure({"action": "remove", "id": peer["id"]})
        self.assertEqual(len(MultiStation(self.player, self.state).list()["stations"]), 1)

    def test_offline_or_revoked_peer_does_not_affect_local_controls(self):
        peer = self.enroll()["stations"][1]["id"]
        for code, state in ((502, "offline"), (424, "pairing")):
            with patch("audio_station.multi_station._remote_player", side_effect=StationError("Échec", code)):
                self.assertEqual(self.master.status(peer)["state"], state)
                self.assertEqual(self.master.status("local")["player"]["name"], "Salle de bain")

    def test_failed_edit_preserves_the_existing_pairing_and_commands_are_scoped(self):
        peer = self.enroll()["stations"][1]["id"]
        with patch("audio_station.multi_station._remote_player", side_effect=StationError("Échec", 424)):
            with self.assertRaises(StationError):
                self.master.configure({"action": "save", "id": peer, "address": "cuisine-demo.local", "token": TOKEN})
        with patch("audio_station.multi_station._remote_player", return_value=PEER) as request:
            with self.assertRaises(StationError):
                self.master.command(peer, {"command": "clear"})
            request.assert_not_called()
            self.master.command(peer, {"command": "pause"})
            request.assert_called_once_with(f"http://{ROOM}:8080", TOKEN, {"command": "pause"})

    def test_addresses_normalize_player_api_urls(self):
        self.assertEqual(station_origin(" HTTP://CHAMBRE-DEMO.LOCAL:8080/api/v1/player "), f"http://{ROOM}:8080")
        for value in ("127.0.0.1", "169.254.169.254", "8.8.8.8", "http://name@chambre.local", "chambre.local/admin"):
            with self.subTest(value=value), self.assertRaises(StationError):
                station_origin(value)

    def test_dns_destinations_require_a_private_address(self):
        with patch("audio_station.multi_station.socket.getaddrinfo", return_value=[(None, None, None, None, ("8.8.8.8", 80))]):
            with self.assertRaises(StationError):
                _resolve_station("chambre-demo.local", 80)
