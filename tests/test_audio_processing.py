from array import array
import bisect
from contextlib import nullcontext
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from audio_station.audio_processing import (EQ_FREQUENCIES, FFT_SIZE, FLAT, FLOOR_DB, SAMPLE_RATE,
                                            FrequencyAnalysis, equalizer_gains, filter_config)
from audio_station.station import Station, StationError, save_json


class AudioProcessingTests(unittest.TestCase):
    def test_graph_uses_only_adjusted_bands(self):
        self.assertEqual(filter_config(FLAT), ("", ""))
        gains = [0] * len(EQ_FREQUENCIES)
        gains[0], gains[-1] = -12, 12
        config, output = filter_config(equalizer_gains(gains))
        self.assertIn("equalizer=f=32:t=o:w=1:g=-12", config)
        self.assertIn("equalizer=f=16000:t=o:w=1:g=12", config)
        self.assertEqual(config.count("equalizer=f="), 2)
        self.assertIn('filters "map_station_eq"', output)

    def test_balance_attenuates_the_opposite_channel(self):
        for value, expected in (
            (-100, "FL=1.00*FL|FR=0.00*FR"),
            (-50, "FL=1.00*FL|FR=0.50*FR"),
            (35, "FL=0.65*FL|FR=1.00*FR"),
            (100, "FL=0.00*FL|FR=1.00*FR"),
        ):
            with self.subTest(value=value):
                config, output = filter_config(FLAT, value)
                self.assertIn(f"aformat=channel_layouts=stereo,pan=stereo|{expected}", config)
                self.assertIn('filters "map_station_eq"', output)

    def test_invalid_gain_configurations(self):
        for value in (None, "0" * len(FLAT), FLAT[1:], (*FLAT[1:], 13),
                      (*FLAT[1:], True), (*FLAT[1:], 1.0)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                equalizer_gains(value)

    def test_silence_and_antiphase_stereo(self):
        analysis = FrequencyAnalysis()
        silence = analysis.levels(bytes(FFT_SIZE * 4))
        self.assertTrue(all(value == FLOOR_DB for value in silence))
        pcm = array("h")
        for index in range(FFT_SIZE):
            sample = round(16384 * math.sin(math.tau * 1000 * index / SAMPLE_RATE))
            pcm.extend((sample, -sample))
        levels = analysis.levels(pcm.tobytes())
        peak = bisect.bisect_right(analysis.edges, 1000) - 1
        self.assertEqual(levels.index(max(levels)), peak)
        self.assertAlmostEqual(levels[peak], -6, delta=1)


class EqualizerStartupTests(unittest.TestCase):
    def test_keeps_saved_correction_when_mpd_socket_is_slow(self):
        station = Station.__new__(Station)
        station.equalizer = (5,) + FLAT[1:]
        station.balance = -20
        station.equalizer_error = ""
        station.mpd_process = Mock()
        station.mpd_process.poll.return_value = None
        station._mpd = Mock(side_effect=[FileNotFoundError(), nullcontext()])
        station._start_mpd = Mock()
        station._stop_mpd = Mock()
        with patch("audio_station.station.time") as clock:
            clock.monotonic.side_effect = [0, 0, 3.2]
            station._start_player()
        station._start_mpd.assert_called_once_with(station.equalizer, station.balance)
        station._stop_mpd.assert_not_called()
        self.assertEqual(station.equalizer_error, "")


class EqualizerPresetTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.state, self.runtime, self.music = (root / name for name in ("state", "runtime", "music"))
        for path in (self.state, self.runtime, self.music):
            path.mkdir()
        self.initial_gains = (4,) + FLAT[1:]
        save_json(self.state / "equalizer.json", {"gains": self.initial_gains, "balance": -15})

    def station(self):
        station = Station(state=self.state, runtime=self.runtime, music=self.music, name="Test",
                          device="default", backend="null")
        self.addCleanup(lambda: None if station.closed else station.close())
        return station

    def test_saves_multiple_presets_and_keeps_the_current_correction(self):
        first = {"name": "Musique", "gains": self.initial_gains, "balance": 20}
        second = {"name": "Parole", "gains": FLAT, "balance": -9}
        station = self.station()
        self.assertEqual(station._audio_processing()["equalizerPresets"], [])
        station.save_equalizer_preset(first)
        self.assertEqual(station.save_equalizer_preset(second), [first, second])
        station.close()

        restarted = self.station()
        self.assertEqual(restarted._audio_processing()["equalizerPresets"], [first, second])
        self.assertEqual((restarted.equalizer, restarted.balance), (self.initial_gains, -15))

    def test_invalid_or_duplicate_preset_does_not_replace_a_saved_preset(self):
        station = self.station()
        preset = {"name": "Écoute", "gains": FLAT, "balance": 0}
        station.save_equalizer_preset(preset)
        for changes, status in (
            ({"name": "  e\u0301coute "}, 409),
            ({"name": "  "}, 400),
            ({"name": "test", "gains": [0]}, 400),
            ({"name": "test", "balance": True}, 400),
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(StationError) as error:
                    station.save_equalizer_preset({**preset, **changes})
                self.assertEqual(error.exception.status, status)
        self.assertEqual(station._read_equalizer_presets(), [preset])
