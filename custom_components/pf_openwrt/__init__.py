"""The PF OpenWrt integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import CONF_DEVICES
from .coordinator import PFOpenWrtController

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.DEVICE_TRACKER,
    Platform.EVENT,
    Platform.SENSOR,
]

type PFOpenWrtConfigEntry = ConfigEntry[PFOpenWrtController]


async def async_setup_entry(
    hass: HomeAssistant, entry: PFOpenWrtConfigEntry
) -> bool:
    """Set up PF OpenWrt from a config entry."""
    controller = PFOpenWrtController(hass, entry.entry_id)
    entry.runtime_data = controller
    # Load the persisted MAC -> hostname map before any connection reports a
    # station, so lease-less APs resolve clients to their stable identity at once.
    await controller.async_load()

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # Start a connection per configured device (options take precedence).
    devices = entry.options.get(CONF_DEVICES) or entry.data.get(CONF_DEVICES) or []
    for device in devices:
        await controller.async_add_device(device)

    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: PFOpenWrtConfigEntry
) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        await entry.runtime_data.async_shutdown()
    return unload_ok


async def _async_update_listener(
    hass: HomeAssistant, entry: PFOpenWrtConfigEntry
) -> None:
    """Reload the entry when options (the device list) change."""
    await hass.config_entries.async_reload(entry.entry_id)
