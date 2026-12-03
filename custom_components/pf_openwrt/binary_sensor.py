"""Binary sensor platform for the PF OpenWrt integration."""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import PFOpenWrtConfigEntry
from .coordinator import PFOpenWrtController
from .entity import PFDeviceEntity
from .models import DeviceState


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PFOpenWrtConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up PF OpenWrt binary sensors."""
    controller = entry.runtime_data

    @callback
    def _add_device(device: DeviceState) -> None:
        async_add_entities([PFDeviceOnlineSensor(controller, device)])

    controller.register_new_device_callback(_add_device)


class PFDeviceOnlineSensor(PFDeviceEntity, BinarySensorEntity):
    """Connectivity of a single OpenWrt device."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_name = "Online"

    def __init__(self, controller: PFOpenWrtController, device: DeviceState) -> None:
        """Initialise the binary sensor."""
        super().__init__(controller, device)
        self._attr_unique_id = f"{device.key}_online"

    @property
    def available(self) -> bool:
        """The connectivity sensor itself is always available."""
        return True

    @property
    def is_on(self) -> bool:
        """Return True if the device is online."""
        device = self._device
        return device is not None and device.online
