"""Describe and adjust the playback mixer of a local ALSA output."""

from dataclasses import dataclass
import os
import re
import subprocess


PCM = re.compile(r"(?:plug)?hw:(?:CARD=)?([A-Za-z0-9_][A-Za-z0-9_.-]*)(?:,(?:DEV=)?([0-9]+))?")
CONTROL = re.compile(r"^Simple mixer control '(.+)',([0-9]+)$", re.MULTILINE)
PLAYBACK = re.compile(r"^[ \t]*[^\n:]+: Playback(?: |$)(.*)$", re.MULTILINE)
DIGITAL = re.compile(r"\b(digital|numérique|s/?pdif|iec958|hdmi)\b", re.IGNORECASE)
ANALOG_CONTROLS = ("Master", "Playback", "PCM", "Headphone", "Speaker", "Digital")
DIGITAL_CONTROLS = ("IEC958", "S/PDIF", "SPDIF", "Digital")


class MixerError(ValueError):
    pass


def _amixer(target, *command):
    try:
        result = subprocess.run(
            ["amixer", "-D", target, "--", *command], capture_output=True, check=True, text=True,
            encoding="utf-8", errors="replace", timeout=3, env={**os.environ, "LC_ALL": "C"},
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise MixerError("Le mixeur matériel de cette sortie audio est indisponible.") from error
    return result.stdout


@dataclass(frozen=True)
class AlsaMixer:
    target: str
    control: str
    volume: int | None
    muted: bool | None

    def status(self):
        return {"volume": self.volume, "muted": self.muted}

    def apply(self, *, volume=None, muted=None):
        change = []
        if volume is not None and self.volume is not None:
            change.append(f"{volume}%")
        if muted is not None and self.muted is not None:
            change.append("mute" if muted else "unmute")
        if change:
            reply = _mixers(self.target, _amixer(self.target, "sset", self.control, "playback", *change))
            return reply[0] if reply else self
        return self


def _mixers(target, contents):
    mixers = []
    parts = CONTROL.split(contents)
    for offset in range(1, len(parts), 3):
        name, index, details = parts[offset:offset + 3]
        playback = " ".join(PLAYBACK.findall(details))
        volumes = re.findall(r"\[([0-9]{1,3})%\]", playback)
        switches = re.findall(r"\[(on|off)\]", playback)
        volume = min(100, max(map(int, volumes))) if volumes else None
        muted = "on" not in switches if switches else None
        if volume is not None or muted is not None:
            mixers.append(AlsaMixer(target, f"{name},{index}", volume, muted))
    return mixers


def mixer_for_output(device, label=""):
    match = PCM.fullmatch(device)
    if device == "default":
        target = device
    elif match:
        target = f"hw:CARD={match[1]}"
        if not label and DIGITAL.search(match[1]):
            label = "HDMI"
    else:
        return None

    try:
        mixers = _mixers(target, _amixer(target, "scontents"))
    except MixerError:
        return None
    controls = DIGITAL_CONTROLS if DIGITAL.search(label) else ANALOG_CONTROLS
    for name in controls:
        matches = [mixer for mixer in mixers if mixer.control.rsplit(",", 1)[0] == name]
        if len(matches) == 1:
            return matches[0]
    return None
