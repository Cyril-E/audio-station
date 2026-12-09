import contextlib
from concurrent.futures import Future
import fcntl
import json
import logging
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit

from .alsa_mixer import MixerError, mixer_for_output
from .airplay_output import AirplayOutput, AirplayOutputError, OUTPUT_NAME
from .audio_processing import (BALANCE_LIMIT, EQ_FREQUENCIES, EQ_LIMIT, EQ_PRESET_LIMIT, FLAT, FLOOR_DB,
                               HIGH_HZ, LOW_HZ, SPECTRUM_OUTPUT, Spectrum, equalizer_gains, equalizer_preset,
                               filter_config)
from .bluetooth import BluetoothError, BluetoothReceiver
from .bluetooth_relay import BluetoothRelay
from .local_music import IMPORT_DIRECTORY, IMPORT_LABEL, LocalMusic, filename
from .mpd import Mpd, MpdCommandError, MpdError, argument, records, seconds, track
from .nas import MOUNT_ID, NetworkLibraries, NetworkLibraryError, redact_storage_message
from .outputs import OutputDiscoveryError, alsa_outputs, pulse_outputs
from .podcasts import PodcastLibrary
from .providers import provider_url
from .sync_audio import OUTPUT_NAME as SYNC_OUTPUT, SyncAudio, SyncAudioError
from .ytcast import YtcastError, YtcastReceiver


LOG = logging.getLogger(__name__)
PAGE = 100
QUEUE_PAGE = 200
QUEUE_LIMIT = 16_384
MPD_READY_TIMEOUT = 8
MPD_STOP_TIMEOUT = 5
# Allow time to restart with the new correction and to restore the previous one on failure.
EQUALIZER_REQUEST_TIMEOUT = 2 * (MPD_READY_TIMEOUT + MPD_STOP_TIMEOUT) + 4
HOOK = Path(__file__).with_name("airplay_hook.py").resolve()


class StationError(ValueError):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def save_json(path, contents):
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     delete=False) as pending:
        try:
            json.dump(contents, pending, ensure_ascii=False)
            pending.flush()
            os.fsync(pending.fileno())
            os.replace(pending.name, path)
        finally:
            Path(pending.name).unlink(missing_ok=True)


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def station_name(value, label="Le nom de la pièce", limit=50):
    if (not isinstance(value, str) or not value.isprintable()
            or not 1 <= len(value.strip().encode()) <= limit):
        raise StationError(f"{label} doit contenir entre 1 et {limit} octets de texte.")
    return value.strip()


def local_path(value, allow_root=False):
    if value == "" and allow_root:
        return value
    if (not isinstance(value, str) or not value or len(value) > 4096
            or "://" in value or value.startswith("/")
            or any(part in ("", ".", "..") for part in value.split("/"))
            or any(char in value for char in "\n\r\0")):
        raise StationError("Chemin de bibliothèque invalide.")
    return value


def flag(value):
    if not isinstance(value, bool):
        raise StationError("Ce réglage doit être activé ou désactivé.")
    return value


def station_preferences(data, previous):
    airplay_name = station_name(data.get("airplayName", previous["airplayName"]), "Le nom AirPlay")
    if any(token in airplay_name for token in ("%", '"', "\\", "${")):
        raise StationError("Le nom AirPlay contient un caractère réservé.")
    return {
        **previous,
        "name": station_name(data.get("name"), "Le nom de la pièce"),
        "airplayName": airplay_name,
        "bluetoothName": station_name(data.get("bluetoothName", previous["bluetoothName"]),
                                      "Le nom Bluetooth", limit=248),
        "airplayEnabled": flag(data.get("airplayEnabled")),
    }


def integer(value, lower, upper):
    if isinstance(value, bool) or not isinstance(value, int) or not lower <= value <= upper:
        raise StationError(f"Saisissez un nombre entier entre {lower} et {upper}.")
    return value


def seek_value(value):
    if isinstance(value, bool) or not isinstance(value, (float, int)) or not 0 <= value < 10**7:
        raise StationError("Position de lecture invalide.")
    return value


def queue_move(value):
    if not isinstance(value, dict):
        raise StationError("Déplacement de titre invalide.")
    return (integer(value.get("id"), 0, 2**31 - 1),
            integer(value.get("target"), 0, 2**31 - 1), flag(value.get("after")))


def queue_move_position(source, target, after):
    if source == target:
        return source
    return target + int(after) - int(source < target)


def config_string(value):
    return json.dumps(str(value), ensure_ascii=False)


class Station:
    def __init__(self, *, state, runtime, music, name, device, desktop=False, backend=None,
                 bluetooth=False, bluetooth_relay=None):
        self.lock = threading.RLock()
        self.state_dir = state
        self.runtime = runtime
        self.music = music
        self.local_music = LocalMusic(music)
        self.backend = backend or ("pulse" if desktop else "alsa")
        self.initial_device = device if self.backend == "alsa" else "default"
        self.output_key = "pulseOutput" if self.backend == "pulse" else "alsaOutput"
        self.config_path = state / "settings.json"
        self.mixer_path = state / "alsa-mixer.json"
        self.episodes_path = state / "episodes.json"
        self.preferences = {"name": station_name(name), "airplayEnabled": True}
        self.preferences.update(read_json(self.config_path))
        self.preferences.setdefault("airplayName", self.preferences["name"])
        self.preferences.setdefault("bluetoothName", self.preferences["name"])
        self.device = self.preferences.get(self.output_key, self.initial_device)
        if bluetooth_relay and self.backend == "alsa" and not desktop:
            self.bluetooth = BluetoothRelay(self.device, bluetooth_relay)
        else:
            self.bluetooth = BluetoothReceiver(self.device, enabled=bluetooth and self.backend == "alsa" and not desktop)
        self.bluetooth_selected = False
        self.episodes = read_json(self.episodes_path)
        self.podcast_library = PodcastLibrary(state, read_json, save_json)
        self._has_podcasts = any(episode.get("source", "podcast") == "podcast" for episode in self.episodes.values())
        self._podcast_player_id = self._podcast_marked = self._podcast_sample = None
        self._podcast_resume = None
        self._next_podcast_check = 0
        self.mpd_endpoint = self.runtime / "mpd.sock"
        self.hook_endpoint = self.runtime / "events.sock"
        self.mpd_binary = shutil.which(os.environ.get("AUDIO_STATION_MPD", "mpd"))
        self.equalizer_path = state / "equalizer.json"
        self.equalizer_presets_path = state / "equalizer-presets.json"
        self.equalizer_presets = self._read_equalizer_presets()
        self.equalizer = FLAT
        self.balance = 0
        try:
            settings = read_json(self.equalizer_path)
            self.equalizer = equalizer_gains(settings.get("gains", FLAT))
            self.balance = integer(settings.get("balance", 0), -BALANCE_LIMIT, BALANCE_LIMIT)
        except (OSError, ValueError, AttributeError):
            LOG.warning("Impossible de lire le réglage de l’égaliseur.")
        self.equalizer_request = None
        self.equalizer_error = ""
        self.spectrum = Spectrum(runtime / "spectrum.fifo")
        self.spectrum_enabled = None
        self.airplay_output = AirplayOutput(state, runtime)
        self.sync_audio = SyncAudio(runtime)
        self.sync_receiver = None
        self.sync_host_volume = None
        self.sync_host_was_playing = False
        self.sync_output_check = (None, 0, False)
        self._airplay_output_initialized = False
        self.ytcast = YtcastReceiver(state, runtime, self.mpd_binary)
        self.ytcast_resume_on_failure = False
        self.airplay_binary = (shutil.which(os.environ.get("AUDIO_STATION_SHAIRPORT", "shairport-sync"))
                               if self.backend != "null" else None)
        self.browser_binary = None
        if desktop and (os.environ.get("WAYLAND_DISPLAY") or os.environ.get("DISPLAY")):
            self.browser_binary = shutil.which("chromium") or shutil.which("chromium-browser")
        self.airplay_mode = "AirPlay"
        self.airplay_backend = "pa" if self.backend == "pulse" else "alsa"
        if self.airplay_binary:
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                version = subprocess.run([self.airplay_binary, "-V"], capture_output=True, text=True,
                                         timeout=3, check=True)
                if re.search(r"(?:^|-)AirPlay2(?:-|$)", version.stdout.strip()):
                    self.airplay_mode = "AirPlay 2"
                if self.backend == "pulse" and "-PulseAudio-" in version.stdout:
                    self.airplay_backend = "pulseaudio"
        self.mpd_process = None
        self.airplay_process = None
        self.airplay_name = None
        self.browser_process = None
        self.external = None
        self.generation = 0
        self.airplay_active = False
        self.retiring = []
        self.attempt_mpd = 0
        self.attempt_airplay = 0
        self.initial_volume = (state / "mpd.state").exists()
        self.queue_version = None
        self.queue = []
        self.closed = False
        self.port = 0
        self.state_lock = (state / "run.lock").open("a")
        try:
            fcntl.flock(self.state_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as err:
            self.state_lock.close()
            raise StationError("MAP Station utilise déjà ce dossier de données.") from err
        self.network = NetworkLibraries(state, self.mpd_endpoint, read_json, save_json)
        self._restore_hardware_mixer()

    def _mpd_output_config(self, output_filter=""):
        output = ""
        if self.backend == "alsa":
            output = f'  device {config_string(self.device)}\n  close_on_pause "yes"\n'
        elif self.backend == "pulse" and self.device != "default":
            output = f"  sink {config_string(self.device)}\n"
        return (f'audio_output {{\n  type "{self.backend}"\n  name "Audio Station"\n'
                f'  mixer_type "software"\n{output}{output_filter}}}\n')

    def _start_mpd(self, gains, balance):
        equalizer, output_filter = filter_config(gains, balance)
        # Feed the channel filter stereo PCM even when successive tracks have different layouts.
        stereo_format = 'audio_output_format "*:*:2"\n' if balance else ""
        spectrum = ""
        try:
            self.spectrum.prepare()
            self.spectrum.reset()
            spectrum = self.spectrum.config(output_filter)
        except OSError:
            LOG.warning("Impossible de démarrer l’analyse audio.", exc_info=True)
        group_output = ""
        try:
            group_output = self.sync_audio.mpd_config(output_filter)
        except (OSError, SyncAudioError):
            LOG.warning("La sortie du groupe synchronisé est indisponible.", exc_info=True)
        config = self.runtime / "mpd.conf"
        config.write_text(
            f"music_directory {config_string(self.music)}\n"
            'database {\n  plugin "simple"\n'
            f"  path {config_string(self.state_dir / 'mpd.db')}\n"
            f"  cache_directory {config_string(self.network.cache)}\n}}\n"
            f"state_file {config_string(self.state_dir / 'mpd.state')}\n"
            'state_file_interval "10"\nrestore_paused "yes"\nauto_update "no"\n'
            'follow_inside_symlinks "no"\nfollow_outside_symlinks "no"\n'
            f"bind_to_address {config_string(self.mpd_endpoint)}\n"
            'zeroconf_enabled "no"\n'
            f"{stereo_format}{equalizer}{self._mpd_output_config(output_filter)}"
            f"{self.airplay_output.mpd_config(output_filter)}{group_output}{spectrum}",
            encoding="utf-8",
        )
        self.mpd_endpoint.unlink(missing_ok=True)
        self.mpd_process = subprocess.Popen([self.mpd_binary, "--no-daemon", "--stderr", str(config)],
                                            stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
        self._airplay_output_initialized = False
        self.spectrum_enabled = None
        threading.Thread(target=self._log_mpd, args=(self.mpd_process.stderr,), daemon=True).start()
        self.network.reconnect()
        self.queue_version = None

    def _stop_mpd(self):
        if self._running(self.mpd_process):
            self.mpd_process.terminate()
            try:
                self.mpd_process.wait(timeout=MPD_STOP_TIMEOUT)
            except subprocess.TimeoutExpired as error:
                raise StationError("Le lecteur se ferme. Réessayez dans quelques secondes.", 409) from error

    def _ready_mpd(self):
        deadline = time.monotonic() + MPD_READY_TIMEOUT
        while self._running(self.mpd_process) and time.monotonic() < deadline:
            try:
                return self._mpd()
            except (OSError, MpdError):
                time.sleep(0.05)
        if self._running(self.mpd_process):
            raise MpdError(f"Le lecteur n’a pas répondu dans les {MPD_READY_TIMEOUT} secondes.")
        raise MpdError("Le lecteur s’est arrêté avant d’être prêt.")

    def _start_player(self):
        gains, balance = (FLAT, 0) if self.equalizer_error else (self.equalizer, self.balance)
        self._start_mpd(gains, balance)
        if any(gains) or balance:
            try:
                with self._ready_mpd():
                    pass
                LOG.info("Réglages de l’égaliseur et de la balance chargés.")
            except MpdError as error:
                self._stop_mpd()
                self.equalizer_error = f"Le lecteur a démarré sans correction. {error}"
                LOG.warning("%s", self.equalizer_error)
                self._start_mpd(FLAT, 0)

    def _audio_processing(self):
        ready = self._running(self.mpd_process)
        return {
            "equalizer": {"available": ready and not self.equalizer_error,
                          "frequencies": EQ_FREQUENCIES, "limit": EQ_LIMIT,
                          "gains": FLAT if self.equalizer_error else self.equalizer,
                          "balance": 0 if self.equalizer_error else self.balance,
                          "error": self.equalizer_error},
            "equalizerPresets": self.equalizer_presets or [],
            "spectrum": {"available": ready and self.spectrum.thread is not None,
                         "low": LOW_HZ, "high": HIGH_HZ, "floor": FLOOR_DB},
        }

    def _read_equalizer_presets(self):
        try:
            stored = read_json(self.equalizer_presets_path).get("presets", [])
            if not isinstance(stored, list) or len(stored) > EQ_PRESET_LIMIT:
                raise ValueError("Liste invalide.")
            presets = [equalizer_preset(item) for item in stored]
            if len({item["name"].casefold() for item in presets}) != len(presets):
                raise ValueError("Noms de préréglages en double.")
            return presets
        except (OSError, ValueError, AttributeError) as error:
            LOG.warning("Impossible de lire les préréglages de l’égaliseur : %s", error)
            return None

    def save_equalizer_preset(self, data):
        try:
            preset = equalizer_preset(data)
        except ValueError as error:
            raise StationError(str(error)) from error
        with self.lock:
            presets = self.equalizer_presets
            if presets is None:
                raise StationError("Les préréglages enregistrés sont illisibles.", 503)
            if any(item["name"].casefold() == preset["name"].casefold() for item in presets):
                raise StationError("Un préréglage porte déjà ce nom.", 409)
            if len(presets) >= EQ_PRESET_LIMIT:
                raise StationError(f"La station peut conserver jusqu’à {EQ_PRESET_LIMIT} préréglages.", 409)
            updated = [*presets, preset]
            save_json(self.equalizer_presets_path, {"presets": updated})
            self.equalizer_presets = updated
            return updated

    def change_equalizer(self, data):
        try:
            gains = equalizer_gains(data.get("gains"))
        except ValueError as error:
            raise StationError(str(error)) from error
        with self.lock:
            balance = integer(data.get("balance", self.balance), -BALANCE_LIMIT, BALANCE_LIMIT)
            if not self._running(self.mpd_process) or self.equalizer_error:
                raise StationError(self.equalizer_error or "Le lecteur est indisponible.", 503)
            if self.equalizer_request:
                raise StationError("Une correction est en cours d’application.", 409)
            if (gains, balance) == (self.equalizer, self.balance):
                return self._audio_processing()["equalizer"]
            result = Future()
            self.equalizer_request = gains, balance, result
        try:
            return result.result(timeout=EQUALIZER_REQUEST_TIMEOUT)
        except TimeoutError as error:
            result.cancel()
            raise StationError("Le lecteur n’a pas confirmé le réglage. Vérifiez la correction affichée.", 503) from error

    def _apply_equalizer(self, gains, balance):
        self._select_player()
        with self._mpd() as mpd:
            playing = dict(mpd.command("status")).get("state") == "play"
            self._checkpoint_podcast(mpd)
        self._stop_mpd()
        # MPD saves the current queue and position on shutdown, with playback paused on restore.
        try:
            self._restart_equalized_player(gains, balance, playing)
            save_json(self.equalizer_path, {"gains": gains, "balance": balance})
        except (OSError, MpdError) as error:
            self._stop_mpd()
            try:
                self._restart_equalized_player(self.equalizer, self.balance, playing)
            except (OSError, MpdError):
                LOG.exception("Impossible de rétablir le lecteur après l’essai de l’égaliseur.")
            raise StationError("Impossible d’appliquer la correction. Le réglage précédent est conservé.", 503) from error
        self.equalizer, self.balance = gains, balance
        return self._audio_processing()["equalizer"]

    def _restart_equalized_player(self, gains, balance, playing):
        self._start_mpd(gains, balance)
        with self._ready_mpd() as mpd:
            if playing and dict(mpd.command("status")).get("state") == "pause":
                mpd.command("pause", 0)

    def spectrum_frame(self):
        return {"levels": self.spectrum.frame()}

    def _sync_spectrum(self, now):
        if self.spectrum.thread is None:
            return
        enabled = self.spectrum.wanted(now)
        if enabled == self.spectrum_enabled:
            return
        try:
            with Mpd(self.mpd_endpoint) as mpd:
                for output in records(mpd.command("outputs"), ("outputid",)):
                    if output["outputname"] == SPECTRUM_OUTPUT:
                        if enabled != (output["outputenabled"] == "1"):
                            mpd.command("enableoutput" if enabled else "disableoutput", output["outputid"])
                        break
                self.spectrum_enabled = enabled
                if not enabled:
                    self.spectrum.reset()
        except (OSError, MpdError):
            LOG.debug("La sortie d’analyse n’est pas encore prête.", exc_info=True)

    def _log_mpd(self, stderr):
        cache_path = re.compile(re.escape(str(self.network.cache)) + r'/[^"\r\n]*')
        with stderr:
            for line in stderr:
                message = redact_storage_message(line.rstrip())
                LOG.info("%s", cache_path.sub("le cache d’une bibliothèque réseau", message))

    def _audio_environment(self):
        if self.backend == "pulse" and self.device != "default":
            return {**os.environ, "PULSE_SINK": self.device}
        return None

    def _start_airplay(self):
        self.generation += 1
        name = self.preferences["airplayName"]
        args = (sys.executable, str(HOOK), str(self.hook_endpoint), str(self.generation))
        start = config_string(shlex.join((*args, "start")))
        end = config_string(shlex.join((*args, "end")))
        output = f'alsa = {{ output_device = {config_string(self.device)}; }};\n' if self.airplay_backend == "alsa" else ""
        config = self.runtime / "shairport.conf"
        config.write_text(
            f'general = {{ name = {config_string(name)}; '
            f'output_backend = "{self.airplay_backend}"; }};\n'
            f'{output}'
            f'sessioncontrol = {{ run_this_before_play_begins = {start}; '
            f'run_this_after_play_ends = {end}; wait_for_completion = "yes"; }};\n',
            encoding="utf-8",
        )
        self.airplay_process = subprocess.Popen([self.airplay_binary, "-c", str(config)],
                                                env=self._audio_environment())
        self.airplay_name = name

    def _mpd(self):
        client = Mpd(self.mpd_endpoint)
        try:
            if not self._airplay_output_initialized:
                if self.sync_host_volume is not None:
                    self._route_synchronized_output(client, True)
                else:
                    if self.airplay_output.binary:
                        self._route_airplay_output(client, bool(self.airplay_output.selected))
                    if self.sync_audio.can_host:
                        self._route_synchronized_output(client, False)
                self._airplay_output_initialized = True
            if not self.initial_volume:
                client.command("setvol", 35)
                self.initial_volume = True
            return client
        except BaseException:
            client.__exit__(None, None, None)
            raise

    @staticmethod
    def _route_airplay_output(mpd, remote):
        outputs = {output["outputname"]: output for output in records(mpd.command("outputs"), ("outputid",))}
        local, airplay = outputs.get("Audio Station"), outputs.get(OUTPUT_NAME)
        if not local or not airplay:
            raise MpdError("Les sorties de lecture MPD ne sont pas prêtes.")
        destination, previous = (airplay, local) if remote else (local, airplay)
        if destination["outputenabled"] == "1" and previous["outputenabled"] == "0":
            return
        volume = int(dict(mpd.command("status")).get("volume", -1))
        # Keep the selected output enabled before disabling the other one so the
        # decoder and the position of the current track stay in place.
        if destination["outputenabled"] == "0":
            mpd.command("enableoutput", destination["outputid"])
        if previous["outputenabled"] == "1":
            mpd.command("disableoutput", previous["outputid"])
        if volume >= 0:
            mpd.command("setvol", volume)

    def _route_synchronized_output(self, mpd, active):
        outputs = {row["outputname"]: row for row in records(mpd.command("outputs"), ("outputid",))}
        target = SYNC_OUTPUT if active else OUTPUT_NAME if self.airplay_output.selected else "Audio Station"
        if target not in outputs:
            raise MpdError("La sortie du groupe synchronisé n’est pas prête.")
        if outputs[target]["outputenabled"] == "0":
            mpd.command("enableoutput", outputs[target]["outputid"])
        for name in ("Audio Station", OUTPUT_NAME, SYNC_OUTPUT):
            if name != target and name in outputs and outputs[name]["outputenabled"] == "1":
                mpd.command("disableoutput", outputs[name]["outputid"])

    def _sync_device_ready(self, *, refresh=False):
        if self.backend == "null" or not self.sync_audio.can_receive:
            return False
        with self.lock:
            device, expires, ready = self.sync_output_check
            now = time.monotonic()
            if refresh or device != self.device or now >= expires:
                try:
                    outputs = alsa_outputs() if self.backend == "alsa" else pulse_outputs()
                    ready = self.device in outputs
                except OutputDiscoveryError:
                    ready = False
                self.sync_output_check = (self.device, now + 15, ready)
            return ready

    @property
    def sync_available(self):
        return self._sync_device_ready()

    def begin_sync_host(self):
        with self.lock:
            self._select_player()
            if self.ytcast.pending is not None or self.sync_host_volume is not None:
                raise StationError("La station utilise déjà une autre diffusion.", 409)
            with self._mpd() as mpd:
                status = dict(mpd.command("status"))
                if int(status.get("playlistlength", 0)) == 0:
                    raise StationError("Choisissez d’abord une musique ou une radio sur la station maître.", 409)
                self.sync_host_was_playing = status.get("state") == "play"
                self.sync_host_volume = int(status.get("volume", -1))
                if self.sync_host_was_playing:
                    self._checkpoint_podcast(mpd, switching=False)
                    mpd.command("pause", 1)
                self._terminate_airplay()
                self._route_synchronized_output(mpd, True)

    def end_sync_host(self, *, rollback=False):
        with self.lock:
            volume = self.sync_host_volume
            if volume is None:
                return
            self.sync_host_volume = None
            try:
                with self._mpd() as mpd:
                    playing = dict(mpd.command("status")).get("state") == "play"
                    if playing:
                        self._checkpoint_podcast(mpd, switching=False)
                        mpd.command("pause", 1)
                    self._route_synchronized_output(mpd, False)
                    if volume >= 0:
                        mpd.command("setvol", volume)
                    if rollback and self.sync_host_was_playing:
                        mpd.command("pause", 0)
            except (OSError, MpdError):
                self._airplay_output_initialized = False
                LOG.warning("Impossible de rétablir la sortie audio après le groupe.", exc_info=True)
            self.attempt_airplay = 0

    def _require_independent_output(self):
        if self.sync_receiver is not None or self.sync_host_volume is not None:
            raise StationError("Terminez le groupe synchronisé pour changer de sortie audio.", 409)

    def join_sync(self, host, port, stream_key, client, session, *, local=False):
        with self.lock:
            if not self._sync_device_ready(refresh=True):
                raise StationError("La sortie audio de cette pièce est indisponible.", 503)
            if self.sync_receiver is not None or not local and self.sync_host_volume is not None:
                raise StationError("Cette pièce est déjà utilisée par un groupe.", 409)
            self._select_player()
            if self.ytcast.pending is not None:
                raise StationError("Le récepteur YouTube Cast démarre sur cette station.", 409)
            was_playing = False
            if not local:
                with self._mpd() as mpd:
                    was_playing = dict(mpd.command("status")).get("state") == "play"
                    if was_playing:
                        self._checkpoint_podcast(mpd, switching=False)
                        mpd.command("pause", 1)
            receiver = self.airplay_process
            self._terminate_airplay()
            try:
                if self._running(receiver):
                    receiver.wait(timeout=3)
                self.sync_audio.start_client(host, port, stream_key, client, self.backend, self.device)
            except (OSError, subprocess.SubprocessError, SyncAudioError) as error:
                self.sync_audio.stop_client()
                self.attempt_airplay = 0
                if was_playing:
                    with contextlib.suppress(OSError, MpdError), self._mpd() as mpd:
                        mpd.command("pause", 0)
                raise StationError("La pièce ne peut pas rejoindre le groupe.", 503) from error
            self.sync_receiver = (host, session, time.monotonic() + 35, was_playing)

    def sync_lease(self, host, session, *, leave=False, rollback=False):
        with self.lock:
            if not self.sync_receiver or self.sync_receiver[:2] != (host, session):
                return {"running": False}
            if leave or not self.sync_audio.client_running:
                self._leave_sync(rollback=rollback)
                return {"running": False}
            self.sync_receiver = (host, session, time.monotonic() + 35, self.sync_receiver[3])
            return {"running": True}

    def _leave_sync(self, *, rollback=False):
        was_playing = self.sync_receiver[3]
        self.sync_receiver = None
        self.sync_audio.stop_client()
        self.attempt_airplay = 0
        if rollback and was_playing:
            with contextlib.suppress(OSError, MpdError), self._mpd() as mpd:
                mpd.command("pause", 0)

    def _local_airplay_names(self):
        return self.preferences["airplayName"], self.airplay_name

    def _recover_airplay_output(self):
        self.airplay_output.selected = ()
        self._airplay_output_initialized = False
        try:
            with Mpd(self.mpd_endpoint) as mpd:
                if dict(mpd.command("status")).get("state") == "play":
                    self._checkpoint_podcast(mpd, switching=False)
                    mpd.command("pause", 1)
                self._route_airplay_output(mpd, False)
                self._airplay_output_initialized = True
        except (OSError, MpdError):
            LOG.warning("Impossible de rétablir la sortie locale après l’arrêt d’OwnTone.")

    @staticmethod
    def _running(process):
        return process is not None and process.poll() is None

    def _terminate_airplay(self):
        self.generation += 1
        if self._running(self.airplay_process):
            self.airplay_process.terminate()
            self.retiring.append((self.airplay_process, time.monotonic() + 4))
        self.airplay_process = None
        self.airplay_name = None
        self.airplay_active = False

    def _terminate_browser(self):
        if self._running(self.browser_process):
            self.browser_process.terminate()
            self.retiring.append((self.browser_process, time.monotonic() + 5))
        self.browser_process = None
        self.external = None

    def maintain(self):
        with self.lock:
            if self.closed:
                return
            now = time.monotonic()
            if self.sync_receiver and (now >= self.sync_receiver[2] or not self.sync_audio.client_running):
                self._leave_sync()
            if self.equalizer_request:
                gains, balance, result = self.equalizer_request
                self.equalizer_request = None
                if result.set_running_or_notify_cancel():
                    try:
                        result.set_result(self._apply_equalizer(gains, balance))
                    except (StationError, OSError, MpdError) as error:
                        result.set_exception(error)
            if self.airplay_output.maintain(self._local_airplay_names()) and self.airplay_output.selected:
                if self.sync_host_volume is not None:
                    self.airplay_output.selected = ()
                else:
                    self._recover_airplay_output()
            if self.ytcast.pending is not None:
                # MPD ties the child to its spawning thread on Linux.
                self._start_ytcast()
            if self.ytcast.maintain():
                self._recover_ytcast()
            if self.ytcast.ready:
                self.ytcast_resume_on_failure = False
            if self.bluetooth_selected and not self.bluetooth.status()["active"]:
                self.bluetooth_selected = False
                self.attempt_airplay = 0
                try:
                    self.bluetooth.stop()
                except BluetoothError as error:
                    LOG.warning("Arrêt Bluetooth après l’interruption du récepteur : %s", error)
            self.retiring = [(proc, deadline) for proc, deadline in self.retiring if self._running(proc)]
            for proc, deadline in self.retiring:
                if now > deadline:
                    with contextlib.suppress(ProcessLookupError):
                        proc.kill()
            if (self.mpd_binary and not self._running(self.mpd_process)
                    and not self.retiring and now >= self.attempt_mpd):
                self.attempt_mpd = now + 8
                try:
                    self._start_player()
                except (OSError, StationError):
                    LOG.exception("Impossible de démarrer MPD")
            if self._running(self.mpd_process):
                self._sync_spectrum(now)
                self.local_music.index(self.mpd_endpoint)
                if self._has_podcasts and now >= self._next_podcast_check:
                    self._next_podcast_check = now + 1
                    try:
                        with Mpd(self.mpd_endpoint) as mpd:
                            self._observe_podcast(mpd)
                    except (MpdError, OSError):
                        LOG.debug("Impossible d’actualiser la position du podcast.", exc_info=True)
            if (self._running(self.airplay_process) and not self.airplay_active
                    and self.airplay_name != self.preferences["airplayName"]):
                self._terminate_airplay()
                self.attempt_airplay = 0
            if not self._running(self.airplay_process):
                self.airplay_active = False
                if (self.airplay_binary and self.preferences["airplayEnabled"]
                        and self.sync_receiver is None and self.sync_host_volume is None and not self.ytcast.active and not self.bluetooth.status()["active"]
                        and not self.retiring and now >= self.attempt_airplay):
                    self.attempt_airplay = now + 8
                    try:
                        self._start_airplay()
                    except OSError:
                        LOG.exception("Impossible de démarrer Shairport Sync")
            if not self._running(self.browser_process):
                self.external = None

    def close(self):
        with self.lock:
            self._checkpoint_podcast()
            self.closed = True
            if self.equalizer_request:
                _, _, result = self.equalizer_request
                if result.set_running_or_notify_cancel():
                    result.set_exception(StationError("La station s’arrête.", 503))
            self.network.close()
            self.ytcast.stop()
            self.airplay_output.close()
            self.sync_audio.close()
            try:
                self.bluetooth.stop()
            except BluetoothError as error:
                LOG.warning("Arrêt Bluetooth : %s", error)
            self._terminate_airplay()
            self._terminate_browser()
            processes = [proc for proc, _ in self.retiring]
            if self._running(self.mpd_process):
                self.mpd_process.terminate()
                processes.append(self.mpd_process)
        for proc in processes:
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        self.spectrum.close()
        self.state_lock.close()

    def airplay_event(self, generation, event):
        if generation != self.generation:
            return
        with self.lock:
            if self.closed or generation != self.generation or not self._running(self.airplay_process):
                return
            if event == "end":
                self.airplay_active = False
            elif event == "start":
                self.airplay_active = True
                self._terminate_browser()
                try:
                    with self._mpd() as mpd:
                        self._checkpoint_podcast(mpd)
                        mpd.command("stop")
                except (MpdError, OSError):
                    LOG.warning("MPD indisponible au démarrage de la diffusion AirPlay")

    def _select_player(self):
        if self.sync_receiver is not None and self.sync_host_volume is None:
            raise StationError("Pilotez cette pièce depuis la station maître du groupe.", 409)
        if self.ytcast.active:
            raise StationError("Quittez le mode YouTube Cast pour reprendre le lecteur.", 409)
        if self.bluetooth.status()["active"]:
            raise StationError("Quittez le mode Bluetooth pour reprendre le lecteur.", 409)
        if self.airplay_active:
            raise StationError("Terminez la diffusion AirPlay sur l’appareil Apple.", 409)
        if self.external:
            raise StationError("Fermez le service web pour reprendre le lecteur.", 409)

    def _track(self, row, *, current=False):
        result = track(row)
        if result["path"].startswith(f"{IMPORT_DIRECTORY}/"):
            result["source"] = "local"
        parsed = urlsplit(result["path"])
        if parsed.hostname == "127.0.0.1" and parsed.path.startswith("/stream/"):
            entry = self.stream_entry(parsed.path.removeprefix("/stream/")) or {}
            result.update(title=entry.get("title", "Épisode de podcast"),
                          artist=entry.get("artist", ""), album=entry.get("album", ""),
                          duration=result["duration"] or entry.get("duration", 0),
                          source=entry.get("source", "podcast"), path=None)
            if current and result["source"] == "radio" and row.get("title"):
                live_title = " ".join("".join(char if char.isprintable() else " " for char in row["title"]).split())[:350]
                if live_title and live_title.casefold() != result["title"].casefold():
                    result["liveTitle"] = live_title
        return result

    def _snapshot(self):
        airplay_available = self._running(self.airplay_process)
        bluetooth = self.bluetooth.status()
        if not bluetooth["active"]:
            bluetooth["name"] = self.preferences["bluetoothName"]
        mpd_available = False
        status = stats = {}
        current = None
        try:
            with self._mpd() as mpd:
                status = dict(mpd.command("status"))
                stats = dict(mpd.command("stats"))
                mpd_available = True
                rows = records(mpd.command("currentsong"))
                current = self._track(rows[0], current=True) if rows else None
                version = self._queue_revision(status)
                if version != self.queue_version:
                    self.queue = [self._track(row) for row in records(mpd.command("playlistinfo", f"0:{QUEUE_PAGE}"))]
                    self.queue_version = version
        except (OSError, MpdError):
            self.queue = []
            self.queue_version = None
        playback = {"play": "playing", "pause": "paused"}.get(status.get("state"), "idle")
        source = current["source"] if current else None
        receiving_group = self.sync_receiver is not None and self.sync_host_volume is None
        if receiving_group:
            source, playback, current = "sync", "external", None
        elif bluetooth["active"]:
            source, playback, current = "bluetooth", "external", None
        elif self.ytcast.active:
            source, playback, current = "ytcast", "external", None
        elif self.airplay_active:
            source, playback, current = "airplay", "playing", None
        elif self.external:
            source, playback, current = "web", "external", None
        volume = int(status.get("volume", -1))
        device = self.device
        if self.backend == "null":
            device = "Aucune sortie locale"
        elif self.backend == "pulse" and self.device == "default":
            device = "Sortie du bureau"
        return {
            **self.preferences,
            "demo": False, "device": device, "localAudio": self.backend != "null",
            "musicDirectory": str(self.music), "mpdAvailable": mpd_available, "desktop": bool(self.browser_binary),
            "syncAvailable": self.sync_available, "receivingGroup": receiving_group,
            "hostingGroup": self.sync_host_volume is not None,
            "airplayAvailable": airplay_available, "airplayMode": self.airplay_mode,
            "airplayAdvertisedName": self.airplay_name if airplay_available else None,
            "airplayOutput": self.airplay_output.status(),
            "bluetooth": bluetooth, "ytcast": self.ytcast.status(self.preferences["name"]),
            "external": self.external, "source": source, "playback": playback, "current": current,
            "audioProcessing": self._audio_processing(),
            "elapsed": seconds(status.get("elapsed")), "volume": volume if volume >= 0 else None,
            "repeat": status.get("repeat") == "1", "shuffle": status.get("random") == "1",
            "queue": self.queue, "queueLength": int(status.get("playlistlength", 0)), "queueVersion": self.queue_version,
            "indexing": "updating_db" in status or self.local_music.pending_index.is_set(),
            "libraryCount": int(stats.get("songs", 0)), "localUploadAvailable": self.local_music.available(),
            "libraryRevision": stats.get("db_update"),
            "playerError": redact_storage_message(status.get("error", "")),
        }

    def snapshot(self):
        with self.lock:
            return self._snapshot()

    def _queue_revision(self, status):
        return f"{self.mpd_process.pid}:{status['playlist']}" if self.mpd_process and "playlist" in status else None

    def queue_window(self, offset, count):
        with self.lock, self._mpd() as mpd:
            status = dict(mpd.command("status"))
            version = self._queue_revision(status)
            end = min(int(status.get("playlistlength", 0)), offset + count)
            queue = []
            for start in range(offset, end, QUEUE_PAGE):
                stop = min(start + QUEUE_PAGE, end)
                queue.extend(self._track(row) for row in records(mpd.command("playlistinfo", f"{start}:{stop}")))
            if version != self._queue_revision(dict(mpd.command("status"))):
                raise StationError("La file a changé. Réessayez pour afficher la suite.", 409)
            return {"queue": queue, "queueVersion": version}

    def remove_import(self, name, revision):
        filename(name)
        path = f"{IMPORT_DIRECTORY}/{name}"
        with self.lock:
            if self._running(self.mpd_process):
                with self._mpd() as mpd:
                    status = dict(mpd.command("status"))
                    if (status.get("state") in ("play", "pause")
                            and dict(mpd.command("currentsong")).get("file") == path):
                        raise StationError("Arrêtez la lecture ou choisissez un autre titre avant de supprimer ce fichier.", 409)
            self.local_music.remove(name, revision)

    def library(self, path, query, offset):
        path = local_path(path, allow_root=True)
        names = self.network.directories()
        names[IMPORT_DIRECTORY] = IMPORT_LABEL
        root = path.partition("/")[0]
        if MOUNT_ID.fullmatch(root) and root not in names:
            raise StationError("Ce partage n’est plus enregistré.", 404)
        with Mpd(self.mpd_endpoint) as mpd:
            if query:
                literal = argument(query)
                # MPD combines filters with AND and negation. Match either the tags or the filename.
                expression = f"(!((!(any contains {literal})) AND (!(file contains {literal}))))"
                result = records(mpd.command("search", expression, "window", f"{offset}:{offset + PAGE + 1}"))
                page = [self._track(row) for row in result[:PAGE]]
                return {"directories": [], "directoryNames": names, "tracks": page, "more": len(result) > PAGE}
            try:
                listing = mpd.command("lsinfo", *((path,) if path else ()))
            except MpdCommandError as error:
                if path != IMPORT_DIRECTORY or str(error) != "No such directory":
                    raise
                listing = []
            result = records(listing, ("file", "directory", "playlist"))
        directories = [
            row["directory"] for row in result if "directory" in row
            and (not MOUNT_ID.fullmatch(row["directory"]) or row["directory"] in names)
        ]
        directories.sort(key=lambda item: names.get(item, item).casefold())
        tracks = [self._track(row) for row in result if "file" in row]
        return {"directories": directories, "tracks": tracks[offset:offset + PAGE],
                "directoryNames": names, "more": len(tracks) > offset + PAGE}

    def network_libraries(self):
        return self.network.public()

    def album_paths(self, album, artist):
        expression = f"(album == {argument(album)})"
        with Mpd(self.mpd_endpoint) as mpd:
            rows = records(mpd.command("find", expression, "window", "0:1001"))
        if artist:
            rows = [row for row in rows if artist.casefold() in {
                row.get("albumartist", "").casefold(), row.get("artist", "").casefold(),
            }]
        def number(row, field):
            return int(match[0]) if (match := re.match(r"[0-9]{1,6}", row.get(field, ""))) else 0

        rows.sort(key=lambda row: (number(row, "disc"), number(row, "track"), row["file"].casefold()))
        if len(rows) > 1000:
            raise StationError("L’album contient trop de résultats. Précisez l’artiste.", 422)
        return [row["file"] for row in rows]

    def network_library_action(self, data):
        try:
            return self.network.action(data, station_name)
        except NetworkLibraryError as error:
            raise StationError(str(error), error.status) from error

    def artwork(self, song_id):
        with Mpd(self.mpd_endpoint) as mpd:
            rows = records(mpd.command("playlistid", song_id))
            if rows:
                path = rows[0]["file"]
                if "://" not in path:
                    return mpd.cover(path)
        return None

    def _observe_podcast(self, mpd, *, resume=True):
        if not self._has_podcasts:
            return
        status = dict(mpd.command("status"))
        playback = status.get("state")
        song_id = status.get("songid")
        identity = (self.mpd_process.pid, song_id) if playback in ("play", "pause") and song_id else None
        changed = identity != self._podcast_player_id
        previous = self._podcast_sample
        episode = previous[0] if previous and not changed else None
        if changed and identity is not None:
            row = dict(mpd.command("currentsong"))
            if row.get("id") != song_id:
                return
            path = row.get("file", "")
            prefix = self._stream_uri("")
            entry = self.stream_entry(path[len(prefix):]) if path.startswith(prefix) else None
            if entry and entry.get("source", "podcast") == "podcast":
                episode = entry

        if changed and previous:
            previous_episode, elapsed, duration = previous
            if resume and duration and duration - elapsed <= min(1.5, duration / 3):
                self.podcast_library.remember_position(previous_episode, 0)
            self.podcast_library.flush_progress(force=True)
        self._podcast_player_id = identity
        if changed:
            self._podcast_resume = None
        if not episode:
            self._podcast_sample = None
            self._podcast_marked = None
            return

        elapsed = seconds(status.get("elapsed"))
        duration = seconds(status.get("duration")) or episode.get("duration", 0)
        if changed and playback == "play" and elapsed < 2:
            position = self.podcast_library.resume_position(episode)
            if position and (not duration or position < duration):
                self._podcast_resume = position, time.monotonic() + 8
        self._podcast_sample = (episode, elapsed, duration)
        if self._podcast_resume:
            position, deadline = self._podcast_resume
            if elapsed >= 4 or time.monotonic() >= deadline:
                self._podcast_resume = None
            elif not resume or playback != "play":
                return
            else:
                try:
                    mpd.command("seekid", song_id, position)
                except MpdCommandError:
                    # MPD can receive a seek before the new HTTP decoder is ready.
                    return
                self._podcast_resume = None
                elapsed = position
                self._podcast_sample = (episode, elapsed, duration)
        if elapsed > 0:
            self.podcast_library.remember_position(episode, elapsed)
            if (playback == "play" and self._podcast_marked != identity
                    and self.podcast_library.mark_playing(episode)):
                self._podcast_marked = identity
        self.podcast_library.flush_progress(force=playback == "pause")

    def _checkpoint_podcast(self, mpd=None, *, switching=True):
        if not self._has_podcasts:
            return
        try:
            if self._running(self.mpd_process):
                if mpd is None:
                    with Mpd(self.mpd_endpoint) as client:
                        self._observe_podcast(client, resume=False)
                else:
                    self._observe_podcast(mpd, resume=False)
            self.podcast_library.flush_progress(force=True)
        except (MpdError, OSError):
            LOG.debug("Impossible d’enregistrer la position du podcast.", exc_info=True)
        finally:
            if switching:
                self._podcast_player_id = self._podcast_marked = self._podcast_sample = None
                self._podcast_resume = None

    def stream_entry(self, key):
        return self.episodes.get(key)

    def _store_stream_entries(self, entries):
        if any(self.episodes.get(key) != entry for key, entry in entries.items()):
            updated = {**self.episodes, **entries}
            save_json(self.episodes_path, updated)
            self.episodes = updated

    def _stream_uri(self, key):
        return f"http://127.0.0.1:{self.port}/stream/{key}"

    @staticmethod
    def _add_to_queue(mpd, location):
        identifier = dict(mpd.command("addid", location)).get("id")
        if identifier is None:
            raise MpdError("Le lecteur n’a pas renvoyé l’identifiant du morceau ajouté.")
        return identifier

    def play_episode(self, episode, immediate):
        with self.lock:
            if immediate:
                self._select_player()
            key = episode["key"]
            self._store_stream_entries({key: episode})
            with self._mpd() as mpd:
                if immediate:
                    self._checkpoint_podcast(mpd)
                identifier = self._add_to_queue(mpd, self._stream_uri(key))
                is_podcast = episode.get("source", "podcast") == "podcast"
                self._has_podcasts |= is_podcast
                if immediate:
                    mpd.command("playid", identifier)
                    if is_podcast:
                        try:
                            self._observe_podcast(mpd)
                        except (MpdError, OSError):
                            LOG.debug("Impossible de reprendre le podcast.", exc_info=True)

    def _rollback_folder(self, identifiers, options):
        commands = [("deleteid", identifier) for identifier in reversed(identifiers)]
        commands.extend(options.items())
        if not commands:
            return True
        restored = True
        try:
            with self._mpd() as mpd:
                for command, value in commands:
                    try:
                        mpd.command(command, value)
                    except MpdCommandError:
                        LOG.warning("MPD a refusé l’annulation de la commande %s", command)
                        restored = False
        except (MpdError, OSError):
            LOG.warning("Impossible de terminer l’annulation des ajouts dans MPD")
            return False
        return restored

    def play_folder(self, entries, immediate: bool) -> int:
        if not entries:
            raise StationError("Ce dossier DLNA ne contient aucun titre audio.", 422)
        streams = {}
        for entry in entries:
            key = entry.get("key")
            media = entry.get("media")
            if (not isinstance(key, str) or not re.fullmatch(r"[a-f0-9]{32}", key)
                    or entry.get("source") != "dlna" or not isinstance(media, str) or not media):
                raise StationError("Le dossier contient un titre DLNA invalide.", 422)
            streams[key] = entry
        return self._queue_tracks([self._stream_uri(entry["key"]) for entry in entries], streams, immediate)

    def play_album(self, paths, immediate=True):
        if not paths:
            raise StationError("Aucun morceau trouvé pour cet album.", 404)
        return self._queue_tracks([local_path(path) for path in paths], {}, immediate)

    def _queue_tracks(self, locations, streams, immediate):
        with self.lock:
            if immediate:
                self._select_player()
            previous = self.episodes
            identifiers = []
            options = {}
            adding = False
            try:
                with self._mpd() as mpd:
                    status = dict(mpd.command("status")) if immediate else {}
                    self._store_stream_entries(streams)
                    for location in locations:
                        adding = True
                        identifiers.append(self._add_to_queue(mpd, location))
                        adding = False
                    if immediate:
                        for option in ("random", "single", "consume"):
                            value = status.get(option, "0")
                            if value != "0":
                                options[option] = value
                                mpd.command(option, 0)
                        self._checkpoint_podcast(mpd, switching=False)
                        mpd.command("playid", identifiers[0])
            except (MpdError, OSError) as error:
                restored = self._rollback_folder(identifiers, options)
                # An interrupted add may have queued a stream without returning its ID.
                if not restored or (adding and not isinstance(error, MpdCommandError)):
                    raise StationError("Le lecteur n’a pas confirmé l’opération. Vérifiez la file d’attente.", 503) from error
                if self.episodes is not previous:
                    try:
                        save_json(self.episodes_path, previous)
                        self.episodes = previous
                    except OSError:
                        LOG.warning("Impossible de restaurer les métadonnées des flux DLNA")
                if isinstance(error, OSError):
                    raise StationError("Le moteur audio est indisponible.", 503) from error
                raise
            return len(identifiers)

    def settings(self, data, device=None):
        with self.lock:
            updated = station_preferences(data, self.preferences)
            if device is not None and device != self.device:
                updated[self.output_key] = device
                self._apply_output(updated, device)
                return
            if updated != self.preferences:
                save_json(self.config_path, updated)
                toggle_airplay = updated["airplayEnabled"] != self.preferences["airplayEnabled"]
                self.preferences = updated
                if toggle_airplay:
                    self._terminate_airplay()
                    self.attempt_airplay = 0

    def outputs(self):
        with self.lock:
            if self.backend == "null":
                return {"available": False, "current": None, "outputs": [],
                        "error": "Aucune sortie locale. Sélectionnez une enceinte AirPlay 2."}
            error = ""
            try:
                if self.backend == "alsa":
                    choices = alsa_outputs()
                else:
                    choices = pulse_outputs()
            except OutputDiscoveryError as cause:
                choices, error = {}, str(cause)
            if self.initial_device not in choices and self.backend == "alsa":
                choices[self.initial_device] = f"Sortie configurée ({self.initial_device})"
            if self.device not in choices:
                choices[self.device] = f"Sortie mémorisée ({self.device})"
            mixer = self._hardware_mixer(choices.get(self.device, ""))
            return {
                "available": not error,
                "current": self.device,
                "outputs": [{"id": output, "label": label} for output, label in choices.items()],
                "error": error,
                "mixer": mixer.status() if mixer else None,
            }

    def select_output(self, data):
        device = data.get("device")
        with self.lock:
            state = self.outputs()
            if not state["available"]:
                raise StationError(state["error"], 503)
            if device != self.device and not any(device == item["id"] for item in state["outputs"]):
                raise StationError("Cette sortie audio n’est plus disponible.", 409)
            if self.airplay_output.selected:
                self._change_airplay_outputs(())
            if device == self.device:
                return state
            self._apply_output({**self.preferences, self.output_key: device}, device)
            return self.outputs()

    def _hardware_mixer(self, label=None):
        if self.backend != "alsa":
            return None
        if label is None:
            label = ""
            with contextlib.suppress(OutputDiscoveryError):
                label = alsa_outputs().get(self.device, "")
        return mixer_for_output(self.device, label)

    def _restore_hardware_mixer(self):
        if self.backend != "alsa":
            return
        try:
            settings = read_json(self.mixer_path).get(self.device)
            if settings and (mixer := self._hardware_mixer()) and mixer.control == settings.get("control"):
                mixer.apply(volume=settings.get("volume"), muted=settings.get("muted"))
        except (OSError, ValueError, AttributeError):
            LOG.warning("Impossible de restaurer le mixeur matériel de %s.", self.device)

    def change_hardware_mixer(self, data):
        with self.lock:
            if data.get("device") != self.device:
                raise StationError("La sortie audio a changé. Redétectez les sorties.", 409)
            mixer = self._hardware_mixer()
            if mixer is None:
                raise StationError("Cette sortie ne propose pas de mixeur matériel.", 409)
            changes = {}
            if "volume" in data and mixer.volume is not None:
                changes["volume"] = integer(data["volume"], 0, 100)
            if "muted" in data and mixer.muted is not None:
                changes["muted"] = flag(data["muted"])
            if not changes:
                raise StationError("Aucun réglage de mixeur disponible pour cette demande.")
            settings = read_json(self.mixer_path)
            previous = settings.get(self.device, {})
            if previous.get("control") != mixer.control:
                previous = {"control": mixer.control}
            try:
                applied = mixer.apply(**changes)
            except MixerError as error:
                raise StationError(str(error), 503) from error
            settings[self.device] = {**previous, **changes}
            try:
                save_json(self.mixer_path, settings)
            except OSError as error:
                raise StationError("Le réglage est appliqué. La station n’a pas pu le mémoriser.", 503) from error
            return applied.status()

    def airplay_output_action(self, data):
        action = data.get("action")
        with self.lock:
            if action == "discover":
                try:
                    self.airplay_output.request_discovery()
                except AirplayOutputError as error:
                    raise StationError(str(error), 503) from error
                return
            if action != "select":
                raise StationError("Commande de sortie AirPlay inconnue.")
            ids = data.get("ids")
            if (not isinstance(ids, list)
                    or any(not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,20}", value) for value in ids)
                    or len(set(ids)) != len(ids)):
                raise StationError("Sélection d’enceintes AirPlay invalide.")
            self._change_airplay_outputs(tuple(ids))

    def _change_airplay_outputs(self, ids):
        self._require_independent_output()
        self._select_player()
        sender = self.airplay_output
        previous = sender.selected
        if ids == previous:
            return
        local_names = self._local_airplay_names()
        try:
            if ids:
                sender.set_outputs(ids, local_names)
            if bool(ids) != bool(previous):
                with self._mpd() as mpd:
                    self._route_airplay_output(mpd, bool(ids))
            if not ids and sender.ready:
                sender.set_outputs((), local_names)
        except (AirplayOutputError, OSError, MpdError) as error:
            if sender.ready:
                with contextlib.suppress(AirplayOutputError):
                    sender.set_outputs(previous, local_names)
            self._airplay_output_initialized = False
            with contextlib.suppress(OSError, MpdError):
                with self._mpd():
                    pass
            message = str(error) if isinstance(error, AirplayOutputError) else "Le lecteur n’a pas pu changer de sortie."
            raise StationError(message, 409) from error
        sender.selected = ids

    def _apply_output(self, updated, device):
        self._require_independent_output()
        self._select_player()
        self._checkpoint_podcast()
        self._terminate_airplay()
        self.attempt_airplay = self.attempt_mpd = 0
        self._stop_mpd()
        # A normal MPD shutdown saves the queue and playback position.
        save_json(self.config_path, updated)
        self.preferences = updated
        self.device = self.bluetooth.device = device
        self._restore_hardware_mixer()

    def _enable_bluetooth(self, status):
        if not status["available"]:
            raise StationError(status["error"] or "Le récepteur Bluetooth est indisponible.", 503)
        self._select_player()
        if self._running(self.mpd_process):
            with self._mpd() as mpd:
                self._checkpoint_podcast(mpd)
                mpd.command("stop")
        receiver = self.airplay_process
        self._terminate_airplay()
        self.attempt_airplay = 0
        if self._running(receiver):
            try:
                receiver.wait(timeout=4)
            except subprocess.TimeoutExpired as error:
                raise StationError("AirPlay se ferme. Réessayez dans quelques secondes.", 409) from error
        self.bluetooth.start(self.preferences["bluetoothName"])
        self.bluetooth_selected = True

    def bluetooth_action(self, data):
        action = data.get("action")
        with self.lock:
            try:
                if action == "disable":
                    self.bluetooth.stop()
                    self.bluetooth_selected = False
                    self.attempt_airplay = 0
                elif action in ("enable", "pair"):
                    self._require_independent_output()
                    status = self.bluetooth.status()
                    activating = not status["active"]
                    if activating:
                        self._enable_bluetooth(status)
                    if action == "pair":
                        try:
                            self.bluetooth.pair()
                        except BluetoothError:
                            if activating:
                                try:
                                    self.bluetooth.stop()
                                except BluetoothError as error:
                                    LOG.warning("Impossible de quitter le mode Bluetooth : %s", error)
                                else:
                                    self.bluetooth_selected = False
                            raise
                else:
                    raise StationError("Commande Bluetooth inconnue.")
            except BluetoothError as error:
                raise StationError(str(error), 409) from error

    def bluetooth_devices(self, data=None):
        forget = None if data is None else data.get("address", "")
        if data is not None and not isinstance(forget, str):
            raise StationError("Adresse Bluetooth invalide.")
        with self.lock:
            try:
                return {"devices": self.bluetooth.devices(forget=forget)}
            except BluetoothError as error:
                raise StationError(str(error), 409) from error

    def ytcast_action(self, data):
        action = data.get("action")
        with self.lock:
            if action == "disable":
                self.ytcast.stop()
                self.ytcast.error = ""
                self.ytcast_resume_on_failure = False
                self.attempt_airplay = 0
                return
            if action != "enable":
                raise StationError("Commande YouTube Cast inconnue.")
            if self.ytcast.active:
                return
            self._require_independent_output()
            self._select_player()
            try:
                self.ytcast.schedule(self.preferences["name"])
            except YtcastError as error:
                raise StationError(str(error), 503) from error

    def _start_ytcast(self):
        try:
            if self.airplay_active:
                raise YtcastError("Terminez la diffusion AirPlay avant d’activer YouTube Cast.")
            receiver = self.airplay_process
            self._terminate_airplay()
            if self._running(receiver):
                receiver.wait(timeout=4)
            with self._mpd() as mpd:
                status = dict(mpd.command("status"))
                if status.get("state") == "play":
                    self._checkpoint_podcast(mpd, switching=False)
                    mpd.command("pause", 1)
                    self.ytcast_resume_on_failure = True
            self.ytcast.start(self._mpd_output_config(), int(status.get("volume", -1)))
            return
        except YtcastError as error:
            self.ytcast.error = str(error)
        except subprocess.TimeoutExpired:
            self.ytcast.error = "AirPlay se ferme. Réessayez dans quelques secondes."
        except (MpdError, OSError):
            self.ytcast.error = "Le moteur audio est indisponible. Réessayez dans quelques secondes."
        self.ytcast.stop()
        self._recover_ytcast()

    def _recover_ytcast(self):
        if self.ytcast_resume_on_failure:
            with contextlib.suppress(MpdError, OSError):
                with self._mpd() as mpd:
                    mpd.command("pause", 0)
        self.ytcast_resume_on_failure = False
        self.attempt_airplay = 0

    def external_action(self, data):
        provider = data.get("provider")
        with self.lock:
            if provider == "close":
                self._terminate_browser()
                return
            self._require_independent_output()
            url = provider_url(provider, data.get("url", ""))
            if not self.browser_binary:
                raise StationError("Le navigateur du Pi nécessite Raspberry Pi OS avec bureau.", 409)
            if self.ytcast.active:
                raise StationError("Quittez le mode YouTube Cast avant d’ouvrir ce service.", 409)
            if self.bluetooth.status()["active"]:
                raise StationError("Quittez le mode Bluetooth avant d’ouvrir ce service.", 409)
            if self.airplay_active:
                raise StationError("Terminez la diffusion AirPlay avant d’ouvrir ce service.", 409)
            with self._mpd() as mpd:
                self._checkpoint_podcast(mpd)
                mpd.command("stop")
            if self.external != provider:
                previous = self.browser_process
                self._terminate_browser()
                if previous is not None:
                    try:
                        previous.wait(timeout=3)
                    except subprocess.TimeoutExpired as err:
                        raise StationError("Chromium est en cours de fermeture. Réessayez.", 409) from err
            profile = self.state_dir / "chromium"
            command = [self.browser_binary, f"--user-data-dir={profile}", "--no-first-run", "--new-window", url]
            process = subprocess.Popen(command, env=self._audio_environment())
            if not self._running(self.browser_process):
                self.browser_process = process
            self.external = provider

    def player_action(self, data):
        action, value = data.get("action"), data.get("value")
        with self.lock, self._mpd() as mpd:
            if action in {"stop", "volume"}:
                if self.sync_receiver is not None and self.sync_host_volume is None:
                    self._select_player()
                if action == "volume" and self.sync_host_volume is not None:
                    raise StationError("Réglez le volume de chaque pièce dans l’onglet Stations.", 409)
            if action in {"toggle", "pause", "resume", "next", "previous", "seek", "play-id", "play-track"}:
                self._select_player()
            if action in {"stop", "clear", "play-id"}:
                self._checkpoint_podcast(mpd)
            elif action in {"next", "previous", "play-track", "remove-id", "toggle", "pause"}:
                self._checkpoint_podcast(mpd, switching=False)
            if action in {"toggle", "pause", "resume"}:
                state = dict(mpd.command("status"))["state"]
                if action == "pause":
                    if state == "play":
                        mpd.command("pause", 1)
                elif state == "stop":
                    mpd.command("play")
                elif action == "toggle" or state == "pause":
                    mpd.command("pause", int(state == "play"))
            elif action in {"stop", "next", "previous", "clear", "update"}:
                mpd.command(action)
                if action == "update":
                    self.network.index_all()
            elif action in {"add-track", "play-track"}:
                path = local_path(value)
                match = records(mpd.command("find", "file", path))
                if not any(row["file"] == path for row in match):
                    raise StationError("Ce titre ne figure plus dans la bibliothèque.", 404)
                identifier = dict(mpd.command("addid", path))["id"]
                if action == "play-track":
                    mpd.command("playid", identifier)
            elif action in {"play-id", "remove-id"}:
                command = "playid" if action == "play-id" else "deleteid"
                mpd.command(command, integer(value, 0, 2**31 - 1))
            elif action == "move-id":
                identifier, anchor, after = queue_move(value)
                origin = dict(mpd.command("playlistid", identifier)).get("pos")
                target = dict(mpd.command("playlistid", anchor)).get("pos")
                if origin is None or target is None:
                    raise StationError("La file a changé. Le titre à déplacer ou sa destination a disparu.", 409)
                source = int(origin)
                destination = queue_move_position(source, int(target), after)
                if source != destination:
                    mpd.command("moveid", identifier, destination)
            elif action == "volume":
                mpd.command("setvol", integer(value, 0, 100))
            elif action == "seek":
                mpd.command("seekcur", seek_value(value))
                self._podcast_resume = None
                self._observe_podcast(mpd, resume=False)
                if value == 0 and self._podcast_sample:
                    self.podcast_library.remember_position(self._podcast_sample[0], 0)
                    self.podcast_library.flush_progress(force=True)
            elif action in {"repeat", "shuffle"}:
                mpd.command("repeat" if action == "repeat" else "random", int(flag(value)))
            else:
                raise StationError("Commande audio inconnue.")
