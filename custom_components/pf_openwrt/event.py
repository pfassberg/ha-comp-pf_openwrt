"""Event platform for the PF OpenWrt integration.

One event entity per OpenWrt device surfaces wifi connect / disconnect / failed
attempts, so that ended and failed connections show up natively in the Home
Assistant logbook and can drive automations.
"""

from __future__ import annotations

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import PFOpenWrtConfigEntry
from .const import SIGNAL_WIFI_EVENT, WIFI_EVENT_TYPES
from .coordinator import PFOpenWrtController
from .entity import PFDeviceEntity
from .models import DeviceState


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PFOpenWrtConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up PF OpenWrt event entities."""
    controller = entry.runtime_data

    @callback
    def _add_device(device: DeviceState) -> None:
        async_add_entities([PFWifiEventEntity(controller, device)])

    controller.register_new_device_callback(_add_device)


class PFWifiEventEntity(PFDeviceEntity, EventEntity):
    """Wifi connect/disconnect/fail events for one OpenWrt device."""

    _attr_name = "Wifi events"
    _attr_icon = "mdi:wifi-alert"
    _attr_event_types = WIFI_EVENT_TYPES

    def __init__(self, controller: PFOpenWrtController, device: DeviceState) -> None:
        """Initialise the event entity."""
        super().__init__(controller, device)
        self._attr_unique_id = f"{device.key}_wifi_event"

    async def async_added_to_hass(self) -> None:
        """Subscribe to this device's wifi events."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_WIFI_EVENT.format(
                    self._controller.entry_id, self._device_key
                ),
                self._handle_event,
            )
        )

    @callback
    def _handle_event(self, event_type: str, attrs: dict) -> None:
        self._trigger_event(event_type, attrs)
        self.async_write_ha_state()
