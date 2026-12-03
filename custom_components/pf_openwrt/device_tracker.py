"""Device tracker platform for the PF OpenWrt integration."""

from __future__ import annotations

from homeassistant.components.device_tracker import ScannerEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import PFOpenWrtConfigEntry
from .coordinator import PFOpenWrtController
from .entity import PFStationEntity
from .models import StationState


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PFOpenWrtConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up PF OpenWrt device trackers."""
    controller = entry.runtime_data

    @callback
    def _add_station(station: StationState) -> None:
        async_add_entities([PFStationTracker(controller, station)])

    controller.register_new_station_callback(_add_station)


class PFStationTracker(PFStationEntity, ScannerEntity):
    """Presence tracker for a single wifi client."""

    _attr_name = None  # the device's own name

    def __init__(self, controller: PFOpenWrtController, station: StationState) -> None:
        """Initialise the tracker."""
        super().__init__(controller, station)
        self._attr_unique_id = f"sta_{station.station_id}"

    @property
    def is_connected(self) -> bool:
        """Return True if the client is currently connected to any AP."""
        station = self._station
        return station is not None and station.connected

    @property
    def ip_address(self) -> str | None:
        """Return the client's IP address."""
        station = self._station
        return station.ip if station else None

    @property
    def mac_address(self) -> str | None:
        """Return the client's MAC address."""
        station = self._station
        return station.mac if station else None

    @property
    def hostname(self) -> str | None:
        """Return the client's DHCP hostname."""
        station = self._station
        return station.hostname if station else None

    @property
    def extra_state_attributes(self) -> dict[str, object]:
        """Return the connected AP, SSID and signal as attributes."""
        station = self._station
        if station is None:
            return {}
        return {
            "connected_ap": station.ap_name,
            "ssid": station.ssid,
            "security": station.security,
            "interface": station.iface,
            "signal": station.signal if station.connected else None,
            "rx_rate": station.rx_rate if station.connected else None,
            "tx_rate": station.tx_rate if station.connected else None,
            "random_mac": station.random_mac,
        }
