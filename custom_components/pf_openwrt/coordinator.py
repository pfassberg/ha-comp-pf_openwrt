"""Connection and state management for the PF OpenWrt integration.

The integration keeps a single config entry (a "hub of hubs"). The
:class:`PFOpenWrtController` owns one :class:`DeviceConnection` per OpenWrt
device and a global registry of stations. Each connection is a persistent TCP
client that reads newline-delimited JSON (NDJSON) pushed by the on-device agent
and updates shared state, notifying entities through the dispatcher.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import contextlib
import json
import logging
import time

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import (
    CONF_HOST,
    CONF_NAME,
    CONF_PORT,
    CONF_TOKEN,
    DEFAULT_PORT,
    EVENT_WIFI,
    RECONNECT_MAX,
    RECONNECT_MIN,
    SIGNAL_DEVICE_UPDATE,
    SIGNAL_NEW_DEVICE,
    SIGNAL_NEW_STATION,
    SIGNAL_STATION_UPDATE,
    SIGNAL_TOTAL_UPDATE,
    SIGNAL_WIFI_EVENT,
    WIFI_CONNECTED,
    WIFI_DISCONNECTED,
    WIFI_FAILED,
)
from .models import (
    DeviceState,
    IfaceTraffic,
    StationState,
    compute_station_id,
    is_random_mac,
)

_LOGGER = logging.getLogger(__name__)


class PFOpenWrtController:
    """Owns all device connections and the global station registry."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """Initialise the controller."""
        self.hass = hass
        self.entry_id = entry_id
        self.devices: dict[str, DeviceState] = {}
        self.stations: dict[str, StationState] = {}

        self._connections: dict[str, DeviceConnection] = {}
        self._new_device_cbs: list[Callable[[DeviceState], None]] = []
        self._new_station_cbs: list[Callable[[StationState], None]] = []
        self._new_iface_cbs: list[Callable[[str, str], None]] = []

    # ------------------------------------------------------------------ setup

    async def async_add_device(self, config: dict) -> None:
        """Start a connection to one OpenWrt device from its config dict."""
        host = config[CONF_HOST]
        port = config.get(CONF_PORT, DEFAULT_PORT)
        # Keyed by host:port until the agent's hello gives us a stable MAC key.
        provisional_key = f"{host}:{port}"
        if provisional_key in self._connections:
            return
        conn = DeviceConnection(self, config, provisional_key)
        self._connections[provisional_key] = conn
        conn.start()

    async def async_shutdown(self) -> None:
        """Stop all connections."""
        await asyncio.gather(
            *(conn.async_stop() for conn in self._connections.values()),
            return_exceptions=True,
        )
        self._connections.clear()

    # -------------------------------------------------------- entity plumbing

    @callback
    def register_new_device_callback(
        self, cb: Callable[[DeviceState], None]
    ) -> None:
        """Register a callback fired for every device, now and in the future."""
        self._new_device_cbs.append(cb)
        for device in list(self.devices.values()):
            cb(device)

    @callback
    def register_new_station_callback(
        self, cb: Callable[[StationState], None]
    ) -> None:
        """Register a callback fired for every station, now and in the future."""
        self._new_station_cbs.append(cb)
        for station in list(self.stations.values()):
            cb(station)

    @callback
    def register_new_iface_callback(
        self, cb: Callable[[str, str], None]
    ) -> None:
        """Register a callback fired for every (device, interface) pair."""
        self._new_iface_cbs.append(cb)
        for device in list(self.devices.values()):
            for iface in list(device.traffic):
                cb(device.key, iface)

    @callback
    def _notify_new_iface(self, device_key: str, iface: str) -> None:
        for cb in list(self._new_iface_cbs):
            cb(device_key, iface)

    @callback
    def _notify_new_device(self, device: DeviceState) -> None:
        async_dispatcher_send(
            self.hass, SIGNAL_NEW_DEVICE.format(self.entry_id), device.key
        )
        for cb in list(self._new_device_cbs):
            cb(device)

    @callback
    def _notify_new_station(self, station: StationState) -> None:
        async_dispatcher_send(
            self.hass, SIGNAL_NEW_STATION.format(self.entry_id), station.station_id
        )
        for cb in list(self._new_station_cbs):
            cb(station)

    @callback
    def _signal_device(self, key: str) -> None:
        async_dispatcher_send(
            self.hass, SIGNAL_DEVICE_UPDATE.format(self.entry_id, key)
        )

    @callback
    def _signal_station(self, station_id: str) -> None:
        async_dispatcher_send(
            self.hass, SIGNAL_STATION_UPDATE.format(self.entry_id, station_id)
        )

    @callback
    def _signal_total(self) -> None:
        async_dispatcher_send(self.hass, SIGNAL_TOTAL_UPDATE.format(self.entry_id))

    @callback
    def fire_wifi_event(
        self,
        ap_key: str,
        event_type: str,
        *,
        mac: str | None,
        hostname: str | None = None,
        iface: str | None = None,
        ssid: str | None = None,
        kind: str | int | None = None,
    ) -> None:
        """Dispatch a wifi connect/disconnect/fail to the event entity and bus."""
        device = self.devices.get(ap_key)
        attrs = {
            "event": event_type,
            "device": device.name if device else ap_key,
            "device_key": ap_key,
            "mac": mac.lower() if mac else None,
            "hostname": hostname,
            "iface": iface,
            "ssid": ssid,
            "kind": kind,
        }
        async_dispatcher_send(
            self.hass,
            SIGNAL_WIFI_EVENT.format(self.entry_id, ap_key),
            event_type,
            attrs,
        )
        self.hass.bus.async_fire(EVENT_WIFI, {"entry_id": self.entry_id, **attrs})

    # --------------------------------------------------------- state mutation

    @callback
    def register_device(self, provisional_key: str, device: DeviceState) -> None:
        """Register (or re-key) a device once its hello is known."""
        is_new = device.key not in self.devices
        self.devices[device.key] = device
        # Move the connection under the stable key.
        conn = self._connections.pop(provisional_key, None)
        if conn is not None:
            conn.key = device.key
            self._connections[device.key] = conn
        if is_new:
            self._notify_new_device(device)
        else:
            self._signal_device(device.key)

    @callback
    def update_device(self, key: str) -> None:
        """Signal that a device's own metrics changed."""
        self._signal_device(key)

    @property
    def total_clients(self) -> int:
        """Total number of currently connected stations across all devices."""
        return sum(1 for s in self.stations.values() if s.connected)

    @callback
    def _get_or_create_station(
        self, mac: str, hostname: str | None
    ) -> tuple[StationState, bool]:
        mac_l = mac.lower()
        station_id = compute_station_id(mac, hostname)
        station = self.stations.get(station_id)
        if station is None:
            # Reuse a station already tracking this MAC — e.g. a connect event
            # carried the DHCP hostname (-> dhcp:<host> id) but this signal
            # event did not, which would otherwise create a duplicate.
            station = self._find_station_by_mac(mac_l)
        if station is None:
            station = StationState(
                station_id=station_id,
                mac=mac_l,
                random_mac=is_random_mac(mac),
                hostname=hostname,
            )
            self.stations[station_id] = station
            return station, True
        # Keep the current MAC on the station so a randomised MAC that changed
        # on reconnect still resolves to this stable (hostname-based) identity.
        station.mac = mac_l
        return station, False

    @callback
    def station_seen(
        self,
        ap_key: str,
        mac: str,
        *,
        hostname: str | None = None,
        iface: str | None = None,
        ssid: str | None = None,
        security: str | None = None,
        ip: str | None = None,
        signal: int | None = None,
        rx_rate: float | None = None,
        tx_rate: float | None = None,
        rx_bytes: int | None = None,
        tx_bytes: int | None = None,
        connected: bool = True,
    ) -> None:
        """Record that a station is present on ``ap_key`` (connect/snapshot/signal)."""
        device = self.devices.get(ap_key)
        station, is_new = self._get_or_create_station(mac, hostname)

        if hostname:
            station.hostname = hostname
        if iface is not None:
            station.iface = iface
        if ssid is not None:
            station.ssid = ssid
        if security is not None:
            station.security = security
        if ip is not None:
            station.ip = ip
        if signal is not None:
            station.signal = signal
        if rx_rate is not None:
            station.rx_rate = rx_rate
        if tx_rate is not None:
            station.tx_rate = tx_rate
        # Guard against the old iwinfo bug that can report negative byte counts.
        if rx_bytes is not None and rx_bytes >= 0:
            station.rx_bytes = rx_bytes
        if tx_bytes is not None and tx_bytes >= 0:
            station.tx_bytes = tx_bytes

        station.connected = connected
        if connected:
            station.ap_key = ap_key
            station.ap_name = device.name if device else ap_key
        station.last_seen = time.time()

        if is_new:
            self._notify_new_station(station)
        else:
            self._signal_station(station.station_id)
        self._signal_total()

    @callback
    def station_gone(self, ap_key: str, mac: str, reason: int | None = None) -> None:
        """Record a disconnect reported by ``ap_key``.

        Ignored if the station has already roamed to another AP, which prevents
        flapping during a roam (the old AP's disconnect arrives after the new
        AP's connect).
        """
        # The disconnect may reference a MAC whose id maps via hostname; try both
        # the direct MAC id and any station currently on this AP with that MAC.
        station = self._find_station_by_mac(mac)
        if station is None:
            return
        if station.ap_key is not None and station.ap_key != ap_key:
            return
        station.connected = False
        station.signal = None
        station.ap_key = None
        station.ap_name = None
        station.last_seen = time.time()
        self._signal_station(station.station_id)
        self._signal_total()

    @callback
    def _find_station_by_mac(self, mac: str) -> StationState | None:
        mac = mac.lower()
        direct = self.stations.get(mac)
        if direct is not None:
            return direct
        for station in self.stations.values():
            if station.mac == mac:
                return station
        return None

    @callback
    def neigh_update(self, ip: str, mac: str, state: str) -> None:
        """Correlate an IP address with a station's MAC (ip monitor neigh)."""
        station = self._find_station_by_mac(mac)
        if station is None:
            return
        if state.upper() in ("FAILED", "INCOMPLETE", "NONE"):
            return
        if station.ip != ip:
            station.ip = ip
            self._signal_station(station.station_id)


class DeviceConnection:
    """A persistent NDJSON TCP client for a single OpenWrt device."""

    def __init__(
        self, controller: PFOpenWrtController, config: dict, key: str
    ) -> None:
        """Initialise the connection."""
        self._controller = controller
        self._hass = controller.hass
        self._config = config
        self.key = key  # provisional (host:port) until hello
        self._host: str = config[CONF_HOST]
        self._port: int = config.get(CONF_PORT, DEFAULT_PORT)
        self._token: str | None = config.get(CONF_TOKEN) or None
        self._name: str = config.get(CONF_NAME) or self._host
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()
        self._device_key: str | None = None

    @callback
    def start(self) -> None:
        """Start the background connection loop."""
        self._task = self._hass.async_create_background_task(
            self._run(), name=f"pf_openwrt {self._host}"
        )

    async def async_stop(self) -> None:
        """Stop the connection loop."""
        self._stop.set()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def _run(self) -> None:
        backoff = RECONNECT_MIN
        while not self._stop.is_set():
            try:
                await self._connect_once()
                backoff = RECONNECT_MIN
            except asyncio.CancelledError:
                raise
            except Exception as err:  # noqa: BLE001 - keep the loop alive
                _LOGGER.debug("Connection to %s failed: %s", self._host, err)
            self._mark_offline()
            if self._stop.is_set():
                break
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=backoff)
            except TimeoutError:
                pass
            backoff = min(backoff * 2, RECONNECT_MAX)

    async def _connect_once(self) -> None:
        reader, writer = await asyncio.open_connection(self._host, self._port)
        try:
            if self._token:
                writer.write(
                    (json.dumps({"cmd": "auth", "token": self._token}) + "\n").encode()
                )
                await writer.drain()
            _LOGGER.debug("Connected to OpenWrt agent at %s:%s", self._host, self._port)
            while not self._stop.is_set():
                line = await reader.readline()
                if not line:
                    break  # EOF
                line = line.strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    _LOGGER.debug("Bad NDJSON line from %s: %r", self._host, line[:200])
                    continue
                self._handle(msg)
        finally:
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()

    @callback
    def _mark_offline(self) -> None:
        if self._device_key and self._device_key in self._controller.devices:
            device = self._controller.devices[self._device_key]
            if device.online:
                device.online = False
                device.client_count = 0
                self._controller.update_device(device.key)
            # Mark this AP's stations as gone.
            for station in list(self._controller.stations.values()):
                if station.ap_key == self._device_key and station.connected:
                    self._controller.station_gone(self._device_key, station.mac)

    # ------------------------------------------------------------ dispatching

    @callback
    def _handle(self, msg: dict) -> None:
        msg_type = msg.get("t")
        handler = getattr(self, f"_on_{msg_type}", None)
        if handler is None:
            if "cmd" not in msg:
                _LOGGER.debug("Unknown message type %r from %s", msg_type, self._host)
            return
        handler(msg)

    @callback
    def _device(self) -> DeviceState | None:
        if self._device_key is None:
            return None
        return self._controller.devices.get(self._device_key)

    @callback
    def _on_hello(self, msg: dict) -> None:
        mac = (msg.get("mac") or "").lower() or None
        key = mac or self.key
        name = self._name or msg.get("host") or self._host
        device = self._controller.devices.get(key) or DeviceState(
            key=key, host=self._host, port=self._port, name=name
        )
        device.host = self._host
        device.port = self._port
        device.name = name
        device.board = msg.get("board")
        device.mac = mac
        device.online = True
        self._device_key = key
        self._controller.register_device(self.key, device)

    @callback
    def _on_snapshot(self, msg: dict) -> None:
        device = self._device()
        if device is None:
            return
        seen_macs: set[str] = set()
        for sta in msg.get("stations", []):
            mac = sta.get("mac")
            if not mac:
                continue
            seen_macs.add(mac.lower())
            self._controller.station_seen(
                device.key,
                mac,
                hostname=sta.get("hostname"),
                iface=sta.get("iface"),
                ssid=sta.get("ssid"),
                security=sta.get("security"),
                ip=sta.get("ip"),
                signal=sta.get("signal"),
                connected=True,
            )
        # Stations previously on this AP but absent from the snapshot are gone.
        for station in list(self._controller.stations.values()):
            if (
                station.ap_key == device.key
                and station.connected
                and station.mac not in seen_macs
            ):
                self._controller.station_gone(device.key, station.mac)
        counts = msg.get("counts") or {}
        device.client_count = int(counts.get("total", 0) or 0)
        self._controller.update_device(device.key)

    @callback
    def _on_sta_connect(self, msg: dict) -> None:
        device = self._device()
        if device is None or not msg.get("mac"):
            return
        self._controller.station_seen(
            device.key,
            msg["mac"],
            hostname=msg.get("hostname"),
            iface=msg.get("iface"),
            ssid=msg.get("ssid"),
            connected=True,
        )
        device.client_count = self._count_on_device(device.key)
        self._controller.update_device(device.key)
        self._controller.fire_wifi_event(
            device.key,
            WIFI_CONNECTED,
            mac=msg["mac"],
            hostname=msg.get("hostname"),
            iface=msg.get("iface"),
            ssid=msg.get("ssid"),
        )

    @callback
    def _on_sta_disconnect(self, msg: dict) -> None:
        device = self._device()
        if device is None or not msg.get("mac"):
            return
        station = self._controller._find_station_by_mac(msg["mac"])
        hostname = station.hostname if station else None
        self._controller.station_gone(device.key, msg["mac"], msg.get("reason"))
        device.client_count = self._count_on_device(device.key)
        self._controller.update_device(device.key)
        self._controller.fire_wifi_event(
            device.key,
            WIFI_DISCONNECTED,
            mac=msg["mac"],
            hostname=hostname,
            kind=msg.get("reason"),
        )

    @callback
    def _on_sta_fail(self, msg: dict) -> None:
        device = self._device()
        if device is None or not msg.get("mac"):
            return
        self._controller.fire_wifi_event(
            device.key,
            WIFI_FAILED,
            mac=msg["mac"],
            iface=msg.get("iface"),
            kind=msg.get("kind"),
        )

    @callback
    def _on_sta_signal(self, msg: dict) -> None:
        device = self._device()
        if device is None or not msg.get("mac"):
            return
        self._controller.station_seen(
            device.key,
            msg["mac"],
            hostname=msg.get("hostname"),
            iface=msg.get("iface"),
            ssid=msg.get("ssid"),
            security=msg.get("security"),
            signal=msg.get("signal"),
            rx_rate=msg.get("rx_rate"),
            tx_rate=msg.get("tx_rate"),
            rx_bytes=msg.get("rx_bytes"),
            tx_bytes=msg.get("tx_bytes"),
            connected=True,
        )

    @callback
    def _on_neigh(self, msg: dict) -> None:
        if msg.get("ip") and msg.get("mac"):
            self._controller.neigh_update(
                msg["ip"], msg["mac"], msg.get("state", "")
            )

    @callback
    def _on_stats(self, msg: dict) -> None:
        device = self._device()
        if device is None:
            return
        load = msg.get("load")
        if isinstance(load, list) and load:
            device.load = [float(x) for x in load[:3]]
        if msg.get("mem_free") is not None:
            device.mem_free = int(msg["mem_free"])
        if msg.get("mem_total") is not None:
            device.mem_total = int(msg["mem_total"])
        if msg.get("uptime") is not None:
            device.uptime = int(msg["uptime"])
        self._controller.update_device(device.key)

    @callback
    def _on_iface_traffic(self, msg: dict) -> None:
        device = self._device()
        if device is None:
            return
        now_ts = float(msg.get("ts") or time.time())
        new_ifaces: list[str] = []
        for it in msg.get("ifaces", []):
            name = it.get("name")
            if not name:
                continue
            rx = int(it.get("rx_bytes", 0) or 0)
            tx = int(it.get("tx_bytes", 0) or 0)
            prev = device.traffic.get(name)
            rx_bps = tx_bps = 0.0
            if prev is not None and prev.ts and now_ts > prev.ts:
                dt = now_ts - prev.ts
                # Guard against counter resets (reboot / wrap).
                if rx >= prev.rx_bytes:
                    rx_bps = (rx - prev.rx_bytes) * 8 / dt
                if tx >= prev.tx_bytes:
                    tx_bps = (tx - prev.tx_bytes) * 8 / dt
            device.traffic[name] = IfaceTraffic(name, rx, tx, rx_bps, tx_bps, now_ts)
            if prev is None:
                new_ifaces.append(name)
        for name in new_ifaces:
            self._controller._notify_new_iface(device.key, name)
        self._controller.update_device(device.key)

    @callback
    def _on_ping(self, msg: dict) -> None:
        return

    @callback
    def _count_on_device(self, key: str) -> int:
        return sum(
            1
            for s in self._controller.stations.values()
            if s.connected and s.ap_key == key
        )
