"""Equalizer configuration and frequency analysis for the MPD player."""

from array import array
import bisect
import cmath
import json
import math
import os
import select
import stat
import threading
import time
from unicodedata import normalize


EQ_FREQUENCIES = (32, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 16000)
FLAT = (0,) * len(EQ_FREQUENCIES)
EQ_LIMIT = 12
BALANCE_LIMIT = 100
EQ_PRESET_LIMIT = 50
EQ_PRESET_NAME_LIMIT = 60
FILTER = "map_station_eq"

SPECTRUM_OUTPUT = "MAP Station Spectrum"
SAMPLE_RATE = 44100
FFT_SIZE = 4096
BAND_COUNT = 48
LOW_HZ, HIGH_HZ = 32, 18000
FLOOR_DB = -84
FRAME_BYTES = 4
REQUEST_TTL = 2
FRAME_TTL = 0.4
FRAME_INTERVAL = 0.12


def equalizer_gains(values):
    if (not isinstance(values, (tuple, list)) or len(values) != len(FLAT)
            or any(type(value) is not int or abs(value) > EQ_LIMIT for value in values)):
        raise ValueError(f"Saisissez un gain entier de −{EQ_LIMIT} à +{EQ_LIMIT} dB pour chaque bande.")
    return tuple(values)


def equalizer_preset(data):
    if not isinstance(data, dict):
        raise ValueError("Préréglage invalide.")
    name = data.get("name")
    name = normalize("NFC", name.strip()) if isinstance(name, str) else ""
    if not name or len(name) > EQ_PRESET_NAME_LIMIT or not name.isprintable():
        raise ValueError(f"Saisissez un nom de 1 à {EQ_PRESET_NAME_LIMIT} caractères.")
    balance = data.get("balance")
    if type(balance) is not int or abs(balance) > BALANCE_LIMIT:
        raise ValueError(f"La balance doit être comprise entre −{BALANCE_LIMIT} et +{BALANCE_LIMIT}.")
    return {"name": name, "gains": equalizer_gains(data.get("gains")), "balance": balance}


def filter_config(gains, balance=0):
    filters = []
    if any(gains):
        filters.append("aformat=sample_fmts=fltp")
        filters.extend(f"equalizer=f={hz}:t=o:w=1:g={gain}"
                       for hz, gain in zip(EQ_FREQUENCIES, gains) if gain)
        filters.append("alimiter=limit=0.97:level=0:latency=1")
    if balance:
        left = 1 - max(balance, 0) / BALANCE_LIMIT
        right = 1 - max(-balance, 0) / BALANCE_LIMIT
        filters.extend(("aformat=channel_layouts=stereo", f"pan=stereo|FL={left:.2f}*FL|FR={right:.2f}*FR"))
    if not filters:
        return "", ""
    graph = ",".join(filters)
    return (f'filter {{\n  plugin "ffmpeg"\n  name "{FILTER}"\n  graph "{graph}"\n}}\n',
            f'  filters "{FILTER}"\n')


class FrequencyAnalysis:
    def __init__(self):
        bits = FFT_SIZE.bit_length() - 1
        self.order = [int(f"{index:0{bits}b}"[::-1], 2) for index in range(FFT_SIZE)]
        self.window = [0.5 - 0.5 * math.cos(math.tau * index / (FFT_SIZE - 1))
                       for index in range(FFT_SIZE)]
        self.normalization = (sum(self.window) * 32768) ** 2
        roots = [cmath.rect(1, -math.tau * index / FFT_SIZE) for index in range(FFT_SIZE // 2)]
        self.stages = [roots[::FFT_SIZE // size] for size in (1 << bit for bit in range(1, bits + 1))]
        self.edges = [LOW_HZ * (HIGH_HZ / LOW_HZ) ** (index / BAND_COUNT)
                      for index in range(BAND_COUNT + 1)]
        self.bands = [[] for _ in range(BAND_COUNT)]
        for index in range(1, FFT_SIZE // 2):
            band = bisect.bisect_right(self.edges, index * SAMPLE_RATE / FFT_SIZE) - 1
            if 0 <= band < BAND_COUNT:
                self.bands[band].append(index)
        # A low-frequency band's width can be smaller than one FFT bin.
        for index, band in enumerate(self.bands):
            if not band:
                center = math.sqrt(self.edges[index] * self.edges[index + 1])
                band.append(round(center * FFT_SIZE / SAMPLE_RATE))

    def levels(self, pcm):
        samples = array("h")
        samples.frombytes(pcm)
        values = [complex(samples[2 * index], samples[2 * index + 1]) * self.window[index]
                  for index in self.order]
        for roots in self.stages:
            half = len(roots)
            for start in range(0, FFT_SIZE, 2 * half):
                for offset, root in enumerate(roots):
                    left = start + offset
                    right = left + half
                    product = values[right] * root
                    values[right] = values[left] - product
                    values[left] += product
        # Opposite bins separate the two channels' combined power, even in antiphase.
        levels = []
        for band in self.bands:
            power = max(abs(values[index]) ** 2 + abs(values[-index]) ** 2 for index in band)
            decibels = 10 * math.log10(max(power / self.normalization, 1e-12))
            levels.append(max(FLOOR_DB, min(0, round(decibels))))
        return levels


class Spectrum:
    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.thread = None
        self.pcm = b""
        self.received = self.requested = self.computed = -math.inf
        self.current = None
        self.analysis = None

    def prepare(self):
        if self.thread is not None:
            return
        if not self.path.exists():
            os.mkfifo(self.path, 0o600)
        if not stat.S_ISFIFO(self.path.lstat().st_mode):
            raise OSError("Le canal d’analyse audio est indisponible.")
        fd = os.open(self.path, os.O_RDWR | os.O_NONBLOCK)
        self.thread = threading.Thread(target=self._read, args=(fd,),
                                       daemon=True, name="audio-spectrum")
        self.thread.start()

    def config(self, output_filter):
        return ('audio_output {\n  type "fifo"\n'
                f'  name "{SPECTRUM_OUTPUT}"\n'
                f'  path {json.dumps(str(self.path))}\n'
                f'  format "{SAMPLE_RATE}:16:2"\n  mixer_type "none"\n  enabled "no"\n'
                f'{output_filter}}}\n')

    def _read(self, fd):
        size = FFT_SIZE * FRAME_BYTES
        try:
            while not self.stop.is_set():
                if not select.select([fd], [], [], 0.15)[0]:
                    continue
                chunk = os.read(fd, size)
                with self.lock:
                    self.pcm = (self.pcm + chunk)[-size:]
                    self.received = time.monotonic()
        finally:
            os.close(fd)

    def wanted(self, now):
        with self.lock:
            return self.thread is not None and now - self.requested < REQUEST_TTL

    def reset(self):
        with self.lock:
            self.pcm = b""
            self.received = self.computed = -math.inf
            self.current = None

    def frame(self):
        with self.lock:
            now = self.requested = time.monotonic()
            if now - self.received > FRAME_TTL or len(self.pcm) != FFT_SIZE * FRAME_BYTES:
                return None
            if now - self.computed >= FRAME_INTERVAL:
                if self.analysis is None:
                    self.analysis = FrequencyAnalysis()
                self.current = self.analysis.levels(self.pcm)
                self.computed = now
            return self.current

    def close(self):
        self.stop.set()
        if self.thread is not None:
            self.thread.join()
