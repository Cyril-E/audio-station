import unittest
from unittest.mock import Mock, patch

from audio_station.demo import DemoStation
from audio_station.multi_station import MultiStation
from audio_station.player_api import PlayerApi
from audio_station.station import StationError
from audio_station.sync_group import SyncGroup


PEER_ID = "a" * 24


class SyncGroupTests(unittest.TestCase):
    def setUp(self):
        station = DemoStation("Maître")
        station.sync_available = True
        station.sync_audio = Mock(can_host=True, server_running=True)
        station.sync_audio.start_server.return_value = (21704, "b" * 64)
        station.sync_audio.connected.return_value = True
        station.begin_sync_host = Mock()
        station.end_sync_host = Mock()
        station.join_sync = Mock()
        station.sync_lease = Mock()
        original_snapshot = station.snapshot
        station.snapshot = lambda: {**original_snapshot(), "syncAvailable": True}
        self.station = station
        self.registry = MultiStation(PlayerApi(station, None, "1.15.0"), None, demo=True)
        self.registry.peers[PEER_ID] = {"origin": "http://piece-demo.local:8080", "name": "Pièce", "token": None}
        self.group = SyncGroup(self.registry)
        self.addCleanup(self.group.close)

    def test_group_feeds_one_player_and_separate_volumes(self):
        peer = {"name": "Pièce", "playback": "idle", "controllable": True, "syncAvailable": True, "volume": 24}
        with patch("audio_station.sync_group._route_to", return_value=("192.168.0.2", "192.168.0.1")), \
                patch("audio_station.sync_group.station_request", return_value=peer):
            self.assertEqual(self.group.action({"action": "start", "ids": ["local", PEER_ID]})["playback"], "playing")
            result = self.group.action({"action": "volume", "id": PEER_ID, "value": 20})
            self.assertEqual([room["volume"] for room in result["rooms"]], [38, 20])
            self.assertEqual(self.group.action({"action": "pause"})["playback"], "paused")
            self.assertFalse(self.group.action({"action": "stop"})["active"])
        self.station.end_sync_host.assert_called_once_with(rollback=False)

    def test_failed_receiver_rolls_back_without_starting_master(self):
        peer = {"name": "Pièce", "playback": "idle", "controllable": True, "syncAvailable": True, "volume": 24}
        with patch("audio_station.sync_group._route_to", return_value=("192.168.0.2", "192.168.0.1")), \
                patch("audio_station.sync_group.station_request", side_effect=[peer, StationError("Absent"), {}]):
            with self.assertRaises(StationError):
                self.group.action({"action": "start", "ids": ["local", PEER_ID]})
        self.assertFalse(self.group.view()["active"])
        self.assertEqual(self.station.snapshot()["playback"], "paused")
        self.station.end_sync_host.assert_called_once_with(rollback=True)
