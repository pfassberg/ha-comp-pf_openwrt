"""Constants for the PF OpenWrt integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "pf_openwrt"

# Config entry data / options keys.
CONF_DEVICES: Final = "devices"
CONF_HOST: Final = "host"
CONF_PORT: Final = "port"
CONF_TOKEN: Final = "token"
CONF_NAME: Final = "name"

DEFAULT_PORT: Final = 8919

# mDNS / zeroconf service type advertised by the OpenWrt agent.
ZEROCONF_TYPE: Final = "_pf-openwrt._tcp.local."

# Agent protocol version this integration understands.
PROTOCOL_VERSION: Final = 1

# Reconnect backoff (seconds).
RECONNECT_MIN: Final = 2
RECONNECT_MAX: Final = 60

# A station is considered stale (and its tracker set to not_home) if no event is
# received for this long while no explicit disconnect arrived. Mostly a safety net.
STATION_STALE_AFTER: Final = 900

# Dispatcher signal templates. Formatted with the config entry id and a key.
SIGNAL_NEW_DEVICE: Final = f"{DOMAIN}_new_device_{{}}"
SIGNAL_DEVICE_UPDATE: Final = f"{DOMAIN}_device_update_{{}}_{{}}"
SIGNAL_NEW_STATION: Final = f"{DOMAIN}_new_station_{{}}"
SIGNAL_STATION_UPDATE: Final = f"{DOMAIN}_station_update_{{}}_{{}}"
SIGNAL_TOTAL_UPDATE: Final = f"{DOMAIN}_total_update_{{}}"
