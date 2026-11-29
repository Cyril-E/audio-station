import json
import os
import re
import subprocess


ALSA_CARD = re.compile(r"^card [0-9]+: ([A-Za-z0-9_.-]+) \[(.+?)\], device ([0-9]+): (.+) \[(.*)\]$")


class OutputDiscoveryError(Exception):
    pass


def _list_devices(*command):
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                                errors="replace", env={**os.environ, "LC_ALL": "C"}, timeout=3)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise OutputDiscoveryError("La détection des sorties audio est indisponible.") from error
    if result.returncode:
        raise OutputDiscoveryError("Le système audio n’a pas pu énumérer ses sorties.")
    return result.stdout


def alsa_outputs():
    outputs = {"default": "Sortie ALSA par défaut"}
    for line in _list_devices("aplay", "-l").splitlines():
        match = ALSA_CARD.fullmatch(line)
        if not match:
            continue
        card, card_label, device, pcm, pcm_label = match.groups()
        label = pcm_label or pcm
        outputs[f"plughw:CARD={card},DEV={device}"] = f"{card_label} · {label}" if label != card_label else label
    return outputs


def pulse_outputs():
    outputs = {"default": "Sortie par défaut du bureau"}
    try:
        sinks = json.loads(_list_devices("pactl", "--format=json", "list", "sinks"))
        for sink in sinks:
            name = sink["name"]
            if not isinstance(name, str) or not name.isprintable():
                continue
            if name != "auto_null":
                outputs[name] = sink.get("description") or name
    except (ValueError, TypeError, KeyError, AttributeError) as error:
        raise OutputDiscoveryError("Les sorties du bureau n’ont pas pu être identifiées.") from error
    return outputs
