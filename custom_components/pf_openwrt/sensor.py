"""Sensor platform for the PF OpenWrt integration."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import SIGNAL_STRENGTH_DECIBELS_MILLIWATT, EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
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
        async_add_entities([PFStationSignalSensor(controller, station)])

    controller.register_new_device_callback(_add_device)
    controller.register_new_station_callback(_add_station)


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
