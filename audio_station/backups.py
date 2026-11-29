"""Portable settings exports and validated restoration."""

from dataclasses import asdict
import logging

from .station import StationError, save_json, station_name, station_preferences


FORMAT = "audio-station-settings"
SCHEMA = 1
MAX_BACKUP_SIZE = 1024 * 1024
PREFERENCES = ("name", "airplayName", "bluetoothName", "airplayEnabled")
LOG = logging.getLogger(__name__)


def create(station, dlna):
    with station.lock:
        return {
            "format": FORMAT,
            "schema": SCHEMA,
            "station": {key: station.preferences[key] for key in PREFERENCES},
            "output": {"backend": station.backend, "device": station.device},
            "shares": station.network.backup(),
            "dlna": dlna.backup(),
        }


def restore(station, dlna, backup):
    if (backup.get("format") != FORMAT or type(backup.get("schema")) is not int
            or backup["schema"] != SCHEMA or not isinstance(backup.get("station"), dict)):
        raise StationError("Ce fichier n’est pas une sauvegarde Audio Station prise en charge.")
    output = backup.get("output")
    if (not isinstance(output, dict) or output.get("backend") not in ("alsa", "pulse", "null")
            or not isinstance(output.get("device"), str) or not output["device"].isprintable()
            or len(output["device"]) > 512):
        raise StationError("La sortie audio de la sauvegarde est invalide.")

    network = station.network
    warnings = []
    with station.lock, network.lock, dlna._lock:
        preferences = station_preferences(backup["station"], station.preferences)
        sources, protected = network.prepare_restore(backup.get("shares"), station_name)
        servers = dlna.prepare_restore(backup.get("dlna"))
        device = None
        if output["backend"] == station.backend and output["device"] != station.device:
            outputs = station.outputs()
            if outputs["available"] and any(item["id"] == output["device"] for item in outputs["outputs"]):
                device = output["device"]
            else:
                warnings.append("La sortie audio sauvegardée est indisponible sur ce Pi.")
        elif output["backend"] != station.backend:
            warnings.append("La sortie sauvegardée correspond à un autre mode audio.")
        if protected:
            warnings.append("Identifiants à ressaisir pour " + ", ".join(protected[:8]) + ".")

        previous = []
        try:
            if sources != network.sources:
                save_json(network.path, sources)
                previous.append((network.path, network.sources))
            if servers != dlna._saved:
                save_json(dlna.path, {key: asdict(value) for key, value in servers.items()})
                previous.append((dlna.path, {key: asdict(value) for key, value in dlna._saved.items()}))
            station.settings(preferences, device)
        except (OSError, StationError):
            for path, original in reversed(previous):
                try:
                    save_json(path, original)
                except OSError:
                    LOG.exception("Impossible de restaurer une configuration après une erreur d’écriture")
            raise
        if sources != network.sources:
            network.sources = sources
            network._wake_worker()
        dlna._saved = servers
        return {"warnings": warnings}
