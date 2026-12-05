"""BlueZ A2DP receiver for an ALSA output."""

import contextlib
import importlib.util
import logging
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time


LOG = logging.getLogger(__name__)
BLUEZ = "org.bluez"
BLUEALSA = "org.bluealsa"
ADAPTER = "org.bluez.Adapter1"
DEVICE = "org.bluez.Device1"
AGENT = "org.bluez.Agent1"
AGENT_MANAGER = "org.bluez.AgentManager1"
AGENT_PATH = "/org/audiostation/BluetoothAgent"
MANAGER = "org.freedesktop.DBus.ObjectManager"
PROPERTIES = "org.freedesktop.DBus.Properties"
PAIRING_SECONDS = 120
ADDRESS = re.compile(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}")
A2DP_SOURCE = "0000110a-0000-1000-8000-00805f9b34fb"
AUDIO_SERVICES = {
    A2DP_SOURCE,
    "0000110b-0000-1000-8000-00805f9b34fb",  # A2DP sink
    "0000110c-0000-1000-8000-00805f9b34fb",  # AVRCP target
    "0000110d-0000-1000-8000-00805f9b34fb",  # Incoming AVDTP authorization
    "0000110e-0000-1000-8000-00805f9b34fb",  # AVRCP
    "0000110f-0000-1000-8000-00805f9b34fb",  # AVRCP controller
}


class BluetoothError(ValueError):
    """A Bluetooth operation that the user can retry or configure."""


def pairing_agent(dbus, receiver, bus):
    class Rejected(dbus.DBusException):
        _dbus_error_name = "org.bluez.Error.Rejected"

    class Agent(dbus.service.Object):
        @dbus.service.method(AGENT, in_signature="", out_signature="")
        def Release(self):
            receiver._agent_released.set()

        @dbus.service.method(AGENT, in_signature="o", out_signature="")
        def RequestAuthorization(self, device):
            if not receiver._is_pairing(device):
                raise Rejected("Pairing is closed")

        @dbus.service.method(AGENT, in_signature="ou", out_signature="")
        def RequestConfirmation(self, device, _passkey):
            self.RequestAuthorization(device)

        @dbus.service.method(AGENT, in_signature="os", out_signature="")
        def AuthorizeService(self, device, uuid):
            if not receiver._is_paired_audio(device, str(uuid).lower()):
                raise Rejected("This device or Bluetooth service is not authorized")

        @dbus.service.method(AGENT, in_signature="o", out_signature="s")
        def RequestPinCode(self, _device):
            raise Rejected("Legacy PIN pairing is not supported")

        @dbus.service.method(AGENT, in_signature="o", out_signature="u")
        def RequestPasskey(self, _device):
            raise Rejected("Passkey entry is not supported")

        @dbus.service.method(AGENT, in_signature="", out_signature="")
        def Cancel(self):
            pass

    return Agent(bus, AGENT_PATH)


class BluetoothReceiver:
    def __init__(self, device, enabled, adapter=None):
        self.device = device
        self.enabled = enabled
        self.adapter = adapter.upper() if adapter and ":" in adapter else adapter
        self.name = ""
        self.error = ""
        self._binary = shutil.which("bluealsa-aplay") if enabled else None
        self._dependencies = bool(self._binary and importlib.util.find_spec("dbus")
                                  and importlib.util.find_spec("gi"))
        self._process = None
        self._dbus = None
        self._bus = None
        self._adapter = None
        self._props = None
        self._previous = {}
        self._agent_bus = None
        self._agent_manager = None
        self._agent = None
        self._agent_thread = None
        self._loop = None
        self._agent_released = threading.Event()
        self._pairing_until = 0

    def _available(self):
        if not self._dependencies:
            return False
        if self.adapter and ":" in self.adapter:
            import dbus

            try:
                return bool(self._adapters(self._objects(dbus, dbus.SystemBus())))
            except dbus.DBusException:
                return False
        return any(Path("/sys/class/bluetooth").glob(self.adapter or "hci[0-9]*"))

    def _running(self):
        return (self._process is not None and self._process.poll() is None
                and self._agent_thread is not None and self._agent_thread.is_alive()
                and not self._agent_released.is_set())

    def status(self):
        active = self._running()
        if self._process is not None and not active and not self.error:
            self.error = "Le récepteur Bluetooth s’est arrêté."
        return {
            "available": self._available(),
            "active": active,
            "pairing": active and time.monotonic() < self._pairing_until,
            "name": self.name,
            "error": self.error,
        }

    def _properties(self, path):
        return self._dbus.Interface(self._bus.get_object(BLUEZ, path, introspect=False), PROPERTIES)

    def _set(self, name, value):
        self._props.Set(ADAPTER, name, value, signature="ssv", timeout=2)

    def _is_device(self, device):
        return self._adapter is not None and str(device).startswith(f"{self._adapter}/dev_")

    def _is_pairing(self, device):
        return self._is_device(device) and time.monotonic() < self._pairing_until

    def _is_paired_audio(self, device, uuid):
        if uuid not in AUDIO_SERVICES or not self._is_device(device):
            return False
        try:
            return bool(self._properties(device).Get(DEVICE, "Paired", timeout=2))
        except self._dbus.DBusException:
            return False

    def _objects(self, dbus, bus):
        manager = dbus.Interface(bus.get_object(BLUEZ, "/", introspect=False), MANAGER)
        return manager.GetManagedObjects(timeout=2)

    def _adapters(self, objects):
        return [(path, props) for path, values in objects.items()
                if (props := values.get(ADAPTER)) and self.adapter in (
                    None, str(path).rsplit("/", 1)[-1], str(props.get("Address", "")).upper(),
                )]

    def devices(self, *, forget=None):
        if not self._dependencies:
            raise BluetoothError("Le récepteur Bluetooth n’est pas installé sur cette station.")
        if forget is not None:
            if not isinstance(forget, str) or not ADDRESS.fullmatch(forget):
                raise BluetoothError("Adresse Bluetooth invalide.")
            forget = forget.upper()

        import dbus

        try:
            bus = dbus.SystemBus()
            objects = self._objects(dbus, bus)
            adapters = self._adapters(objects)
            if not adapters:
                raise BluetoothError("Aucun adaptateur Bluetooth n’est disponible pour cette station.")
            adapter = min(adapters, key=lambda item: (item[0] != self._adapter, item[0]))[0]
            paired = []
            for path, values in objects.items():
                device = values.get(DEVICE, {})
                if device.get("Adapter") != adapter or not device.get("Paired"):
                    continue
                address = str(device.get("Address", "")).upper()
                if not ADDRESS.fullmatch(address):
                    continue
                if address == forget:
                    endpoint = bus.get_object(BLUEZ, adapter, introspect=False)
                    dbus.Interface(endpoint, ADAPTER).RemoveDevice(dbus.ObjectPath(path), timeout=3)
                    continue
                name = str(device.get("Alias") or device.get("Name") or address).strip()
                paired.append({"address": address, "name": name if name.isprintable() else address,
                               "connected": bool(device.get("Connected"))})
        except dbus.DBusException as error:
            LOG.warning("Impossible de gérer les appareils Bluetooth jumelés : %s", error)
            raise BluetoothError("Le système Bluetooth n’a pas pu traiter la demande.") from error
        return sorted(paired, key=lambda device: (device["name"].casefold(), device["address"]))

    def _open(self):
        import dbus
        import dbus.service
        from dbus.mainloop import glib
        from gi.repository import GLib

        self._dbus = dbus
        glib.threads_init()
        self._bus = dbus.SystemBus(private=True)
        if not self._bus.name_has_owner(BLUEALSA):
            raise BluetoothError("Le service audio Bluetooth BlueALSA est indisponible.")
        adapters = self._adapters(self._objects(dbus, self._bus))
        if not adapters:
            raise BluetoothError("Aucun adaptateur Bluetooth n’est disponible pour cette station.")
        self._adapter, self._previous = min(adapters)
        self._props = self._properties(self._adapter)
        try:
            self._set("Powered", dbus.Boolean(True))
        except dbus.DBusException as error:
            LOG.warning("Impossible d’allumer l’adaptateur Bluetooth : %s", error)
            raise BluetoothError("Impossible d’allumer l’adaptateur. Vérifiez le blocage radio Bluetooth.") from error
        self._set("Discoverable", dbus.Boolean(False))
        self._set("Pairable", dbus.Boolean(False))
        self._set("Alias", dbus.String(self.name))

        self._agent_released.clear()
        self._agent_bus = dbus.SystemBus(private=True, mainloop=glib.DBusGMainLoop())
        self._agent = pairing_agent(dbus, self, self._agent_bus)
        bluez = self._agent_bus.get_object(BLUEZ, "/org/bluez", introspect=False)
        self._agent_manager = dbus.Interface(bluez, AGENT_MANAGER)
        agent_path = dbus.ObjectPath(AGENT_PATH)
        self._agent_manager.RegisterAgent(agent_path, "NoInputNoOutput", timeout=2)
        self._agent_manager.RequestDefaultAgent(agent_path, timeout=2)
        self._loop = GLib.MainLoop()
        self._agent_thread = threading.Thread(target=self._loop.run, daemon=True, name="bluez-agent")
        self._agent_thread.start()

    def start(self, name):
        if self._running():
            return
        self.stop()
        if not self.enabled:
            raise BluetoothError("Le récepteur Bluetooth n’est pas installé sur cette station.")
        if not self._available():
            raise BluetoothError("L’adaptateur Bluetooth ou ses services sont indisponibles.")
        self.name = name
        self.error = ""
        try:
            self._open()
            command = [self._binary, "--single-audio", "-D", self.device]
            if self.adapter is not None:
                # The shared card's hardware mixer is managed by the station.
                command.append("--volume=software")
            self._process = subprocess.Popen(command)
            try:
                self._process.wait(timeout=0.15)
            except subprocess.TimeoutExpired:
                return
            raise BluetoothError("Le lecteur audio Bluetooth BlueALSA n’a pas démarré.")
        except BluetoothError:
            self.stop()
            raise
        except (OSError, ImportError, RuntimeError) as error:
            self.stop()
            LOG.warning("Impossible de démarrer le récepteur Bluetooth : %s", error)
            raise BluetoothError("Le récepteur Bluetooth n’a pas démarré.") from error
        except self._dbus.DBusException as error:
            self.stop()
            LOG.warning("BlueZ a refusé le démarrage du récepteur : %s", error)
            raise BluetoothError("BlueZ a refusé l’activation du récepteur Bluetooth.") from error

    def pair(self):
        if not self._running():
            raise BluetoothError("Activez le récepteur Bluetooth avant de lancer l’appairage.")
        self._pairing_until = 0
        try:
            self._set("Discoverable", self._dbus.Boolean(False))
            self._set("Pairable", self._dbus.Boolean(False))
            self._set("PairableTimeout", self._dbus.UInt32(PAIRING_SECONDS))
            self._set("DiscoverableTimeout", self._dbus.UInt32(PAIRING_SECONDS))
            self._pairing_until = time.monotonic() + PAIRING_SECONDS
            self._set("Pairable", self._dbus.Boolean(True))
            self._set("Discoverable", self._dbus.Boolean(True))
        except self._dbus.DBusException as error:
            self._close_pairing()
            raise BluetoothError("L’appairage Bluetooth n’a pas pu être ouvert.") from error

    def _close_pairing(self):
        self._pairing_until = 0
        if self._props is not None:
            for name in ("Discoverable", "Pairable"):
                with contextlib.suppress(self._dbus.DBusException):
                    self._set(name, self._dbus.Boolean(False))

    def _disconnect_audio(self):
        try:
            endpoint = self._bus.get_object(BLUEALSA, "/org/bluealsa", introspect=False)
            manager = self._dbus.Interface(endpoint, MANAGER)
            objects = manager.GetManagedObjects(timeout=2)
        except self._dbus.DBusException as error:
            LOG.debug("Liste des connexions Bluetooth indisponible : %s", error)
            return
        pcms = (values.get("org.bluealsa.PCM1", {}) for values in objects.values())
        devices = {pcm.get("Device") for pcm in pcms if pcm.get("Transport") == "A2DP-sink"}
        for device in devices:
            if self._is_device(device):
                try:
                    endpoint = self._bus.get_object(BLUEZ, device, introspect=False)
                    self._dbus.Interface(endpoint, DEVICE).DisconnectProfile(A2DP_SOURCE, timeout=2)
                except self._dbus.DBusException as error:
                    LOG.debug("Le profil audio Bluetooth n’a pas pu être déconnecté : %s", error)

    def stop(self):
        self._close_pairing()
        if self._process is not None:
            if self._process.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    self._process.terminate()
                try:
                    self._process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(ProcessLookupError):
                        self._process.kill()
                    self._process.wait()
            self._process = None

        if self._agent_manager is not None:
            with contextlib.suppress(self._dbus.DBusException):
                self._agent_manager.UnregisterAgent(self._dbus.ObjectPath(AGENT_PATH), timeout=2)
            self._agent_manager = None
        if self._loop is not None:
            self._loop.quit()
            self._agent_thread.join(timeout=2)
            self._loop = self._agent_thread = None
        if self._agent is not None:
            self._agent.remove_from_connection()
            self._agent = None
        if self._agent_bus is not None:
            self._agent_bus.close()
            self._agent_bus = None

        if self._props is not None:
            if self._previous.get("Powered"):
                self._disconnect_audio()
            for name in ("Alias", "DiscoverableTimeout", "PairableTimeout", "Powered"):
                with contextlib.suppress(self._dbus.DBusException):
                    self._set(name, self._previous[name])
            self._props = self._adapter = None
            self._previous = {}
        if self._bus is not None:
            self._bus.close()
            self._bus = None
