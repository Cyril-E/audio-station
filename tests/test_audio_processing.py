from array import array
import bisect
import math
import unittest

from audio_station.audio_processing import (EQ_FREQUENCIES, FFT_SIZE, FLAT, FLOOR_DB, SAMPLE_RATE,
                                            FrequencyAnalysis, equalizer_gains, filter_config)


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
