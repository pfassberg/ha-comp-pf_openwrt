"""Sensor platform for the PF OpenWrt integration."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import (
    SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    EntityCategory,
    UnitOfDataRate,
    UnitOfInformation,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import PFOpenWrtConfigEntry
from .const import DOMAIN, SIGNAL_TOTAL_UPDATE
from .coordinator import PFOpenWrtController
from .entity import PFDeviceEntity, PFStationEntity
from .models import DeviceState, StationState


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PFOpenWrtConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up PF OpenWrt sensors."""
    controller = entry.runtime_data

    # One global "total connected clients" sensor.
    async_add_entities([PFTotalClientsSensor(controller)])

    @callback
    def _add_device(device: DeviceState) -> None:
        async_add_entities(
            [
                PFDeviceClientCountSensor(controller, device),
                PFDeviceLoadSensor(controller, device),
                PFDeviceMemFreeSensor(controller, device),
            ]
        )

    @callback
    def _add_station(station: StationState) -> None:
        async_add_entities(
            [
                PFStationSignalSensor(controller, station),
                PFStationConnectedApSensor(controller, station),
                PFStationTrafficSensor(controller, station, "rx_bytes", "Download"),
                PFStationTrafficSensor(controller, station, "tx_bytes", "Upload"),
            ]
        )

    @callback
    def _add_iface(device_key: str, iface: str) -> None:
        device = controller.devices.get(device_key)
        if device is None:
            return
        async_add_entities(
            PFIfaceTrafficSensor(controller, device, iface, metric)
            for metric in TRAFFIC_METRICS
        )

    controller.register_new_device_callback(_add_device)
    controller.register_new_station_callback(_add_station)
    controller.register_new_iface_callback(_add_iface)


class PFTotalClientsSensor(SensorEntity):
    """Total number of connected wifi clients across all OpenWrt devices."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_icon = "mdi:account-group"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_name = "Total wifi clients"

    def __init__(self, controller: PFOpenWrtController) -> None:
        """Initialise the sensor."""
        self._controller = controller
        self._attr_unique_id = f"{controller.entry_id}_total_clients"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, f"{controller.entry_id}_summary")},
            "name": "PF OpenWrt",
            "manufacturer": "OpenWrt",
            "entry_type": "service",
        }

    @property
    def native_value(self) -> int:
        """Return the total connected client count."""
        return self._controller.total_clients

    async def async_added_to_hass(self) -> None:
        """Subscribe to total updates."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_TOTAL_UPDATE.format(self._controller.entry_id),
                self.async_write_ha_state,
            )
        )


class PFDeviceClientCountSensor(PFDeviceEntity, SensorEntity):
    """Connected wifi clients on a single OpenWrt device."""

    _attr_icon = "mdi:access-point"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_name = "Wifi clients"

    def __init__(self, controller: PFOpenWrtController, device: DeviceState) -> None:
        """Initialise the sensor."""
        super().__init__(controller, device)
        self._attr_unique_id = f"{device.key}_clients"

    @property
    def native_value(self) -> int | None:
        """Return the client count for this device."""
        device = self._device
        return device.client_count if device else None

    @property
    def available(self) -> bool:
        """Count is meaningful only while online."""
        return super().available

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        """List the names of the clients currently connected to this device."""
        device = self._device
        if device is None:
            return {}
        clients = sorted(
            station.name
            for station in self._controller.stations.values()
            if station.connected and station.ap_key == device.key
        )
        return {"clients": clients}


class PFDeviceLoadSensor(PFDeviceEntity, SensorEntity):
    """1-minute load average on a single OpenWrt device."""

    _attr_icon = "mdi:cpu-32-bit"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_name = "Load"
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_suggested_display_precision = 2

    def __init__(self, controller: PFOpenWrtController, device: DeviceState) -> None:
        """Initialise the sensor."""
        super().__init__(controller, device)
        self._attr_unique_id = f"{device.key}_load"

    @property
    def native_value(self) -> float | None:
        """Return the 1-minute load average."""
        device = self._device
        return device.load_1m if device else None


class PFDeviceMemFreeSensor(PFDeviceEntity, SensorEntity):
    """Free memory on a single OpenWrt device."""

    _attr_icon = "mdi:memory"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_device_class = SensorDeviceClass.DATA_SIZE
    _attr_native_unit_of_measurement = "B"
    _attr_suggested_unit_of_measurement = "MB"
    _attr_name = "Free memory"
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, controller: PFOpenWrtController, device: DeviceState) -> None:
        """Initialise the sensor."""
        super().__init__(controller, device)
        self._attr_unique_id = f"{device.key}_mem_free"

    @property
    def native_value(self) -> int | None:
        """Return free memory in bytes."""
        device = self._device
        return device.mem_free if device else None


class PFStationSignalSensor(PFStationEntity, SensorEntity):
    """Signal strength of a single wifi client."""

    _attr_icon = "mdi:wifi"
    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_name = "Signal"

    def __init__(self, controller: PFOpenWrtController, station: StationState) -> None:
        """Initialise the sensor."""
        super().__init__(controller, station)
        self._attr_unique_id = f"sta_{station.station_id}_signal"

    @property
    def native_value(self) -> int | None:
        """Return the signal strength in dBm (None when disconnected)."""
        station = self._station
        if station is None or not station.connected:
            return None
        return station.signal

    @property
    def available(self) -> bool:
        """Signal is available while the station is connected."""
        station = self._station
        return station is not None and station.connected


class PFStationConnectedApSensor(PFStationEntity, SensorEntity):
    """The access point a wifi client is currently connected to.

    Unlike the device-registry ``via_device`` relationship (which HA reads
    only when the entity is first registered), this sensor updates live as
    the client roams between APs, so it is usable in history and automations.
    """

    _attr_icon = "mdi:access-point-network"
    _attr_name = "Connected AP"

    def __init__(self, controller: PFOpenWrtController, station: StationState) -> None:
        """Initialise the sensor."""
        super().__init__(controller, station)
        self._attr_unique_id = f"sta_{station.station_id}_connected_ap"

    @property
    def native_value(self) -> str | None:
        """Return the current AP name (None when disconnected)."""
        station = self._station
        if station is None or not station.connected:
            return None
        return station.ap_name

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        """Expose the SSID and interface alongside the AP name."""
        station = self._station
        if station is None or not station.connected:
            return {}
        return {"ssid": station.ssid, "interface": station.iface}


class PFStationTrafficSensor(PFStationEntity, SensorEntity):
    """Cumulative traffic (bytes) for a single wifi client."""

    _attr_device_class = SensorDeviceClass.DATA_SIZE
    _attr_native_unit_of_measurement = UnitOfInformation.BYTES
    _attr_suggested_unit_of_measurement = UnitOfInformation.MEGABYTES
    _attr_state_class = SensorStateClass.TOTAL_INCREASING

    def __init__(
        self,
        controller: PFOpenWrtController,
        station: StationState,
        metric: str,
        label: str,
    ) -> None:
        """Initialise the sensor."""
        super().__init__(controller, station)
        self._metric = metric
        self._attr_name = label
        self._attr_icon = (
            "mdi:download" if metric == "rx_bytes" else "mdi:upload"
        )
        self._attr_unique_id = f"sta_{station.station_id}_{metric}"

    @property
    def native_value(self) -> int | None:
        """Return the cumulative byte count."""
        station = self._station
        if station is None:
            return None
        return getattr(station, self._metric)


@dataclass(frozen=True, kw_only=True)
class _TrafficMetric:
    """Describes one per-interface traffic sensor."""

    label: str
    device_class: SensorDeviceClass
    unit: str
    state_class: SensorStateClass
    suggested_unit: str | None = None
    rate: bool = False


TRAFFIC_METRICS: dict[str, _TrafficMetric] = {
    "rx_bytes": _TrafficMetric(
        label="RX",
        device_class=SensorDeviceClass.DATA_SIZE,
        unit=UnitOfInformation.BYTES,
        suggested_unit=UnitOfInformation.MEGABYTES,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    "tx_bytes": _TrafficMetric(
        label="TX",
        device_class=SensorDeviceClass.DATA_SIZE,
        unit=UnitOfInformation.BYTES,
        suggested_unit=UnitOfInformation.MEGABYTES,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    "rx_bps": _TrafficMetric(
        label="RX rate",
        device_class=SensorDeviceClass.DATA_RATE,
        unit=UnitOfDataRate.BITS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        rate=True,
    ),
    "tx_bps": _TrafficMetric(
        label="TX rate",
        device_class=SensorDeviceClass.DATA_RATE,
        unit=UnitOfDataRate.BITS_PER_SECOND,
        state_class=SensorStateClass.MEASUREMENT,
        rate=True,
    ),
}


class PFIfaceTrafficSensor(PFDeviceEntity, SensorEntity):
    """Traffic counter / rate for one interface on an OpenWrt device."""

    def __init__(
        self,
        controller: PFOpenWrtController,
        device: DeviceState,
        iface: str,
        metric: str,
    ) -> None:
        """Initialise the sensor."""
        super().__init__(controller, device)
        self._iface = iface
        self._metric = metric
        m = TRAFFIC_METRICS[metric]
        self._attr_name = f"{iface} {m.label}"
        self._attr_unique_id = f"{device.key}_{iface}_{metric}"
        self._attr_device_class = m.device_class
        self._attr_native_unit_of_measurement = m.unit
        self._attr_state_class = m.state_class
        if m.suggested_unit:
            self._attr_suggested_unit_of_measurement = m.suggested_unit
        self._attr_icon = "mdi:swap-vertical"

    @property
    def native_value(self) -> float | int | None:
        """Return the metric value for this interface."""
        device = self._device
        if device is None:
            return None
        traffic = device.traffic.get(self._iface)
        if traffic is None:
            return None
        value = getattr(traffic, self._metric)
        if TRAFFIC_METRICS[self._metric].rate:
            return round(value)
        return value
