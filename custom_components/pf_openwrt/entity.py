"""Base entities for the PF OpenWrt integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import (
    DOMAIN,
    SIGNAL_DEVICE_UPDATE,
    SIGNAL_STATION_UPDATE,
)
from .coordinator import PFOpenWrtController
from .models import DeviceState, StationState


class PFDeviceEntity(Entity):
    """Base entity bound to one OpenWrt device."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self, controller: PFOpenWrtController, device: DeviceState
    ) -> None:
        """Initialise the entity."""
        self._controller = controller
        self._device_key = device.key

    @property
    def _device(self) -> DeviceState | None:
        return self._controller.devices.get(self._device_key)

    @property
    def available(self) -> bool:
        """Return True if the OpenWrt device is online."""
        device = self._device
        return device is not None and device.online

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info for the OpenWrt device."""
        device = self._device
        connections = set()
        if device and device.mac:
            connections.add((CONNECTION_NETWORK_MAC, device.mac))
        return DeviceInfo(
            identifiers={(DOMAIN, self._device_key)},
            connections=connections,
            name=device.name if device else self._device_key,
            manufacturer="OpenWrt",
            model=device.board if device else None,
            configuration_url=f"http://{device.host}" if device else None,
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe to device updates."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_DEVICE_UPDATE.format(
                    self._controller.entry_id, self._device_key
                ),
                self.async_write_ha_state,
            )
        )


class PFStationEntity(Entity):
    """Base entity bound to one wifi client (STA)."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self, controller: PFOpenWrtController, station: StationState
    ) -> None:
        """Initialise the entity."""
        self._controller = controller
        self._station_id = station.station_id

    @property
    def _station(self) -> StationState | None:
        return self._controller.stations.get(self._station_id)

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info for the client device."""
        station = self._station
        connections = set()
        if station and not station.random_mac:
            connections.add((CONNECTION_NETWORK_MAC, station.mac))
        # Parent the client under the integration hub, not a specific AP:
        # a roaming client is not owned by one AP, and via_device is read
        # once at registration so it would otherwise stick on the first AP.
        return DeviceInfo(
            identifiers={(DOMAIN, f"sta_{self._station_id}")},
            connections=connections,
            name=station.name if station else self._station_id,
            manufacturer="Wi-Fi client",
            via_device=(DOMAIN, f"{self._controller.entry_id}_summary"),
        )

    async def async_added_to_hass(self) -> None:
        """Subscribe to station updates."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_STATION_UPDATE.format(
                    self._controller.entry_id, self._station_id
                ),
                self.async_write_ha_state,
            )
        )
