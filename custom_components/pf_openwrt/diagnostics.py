"""Diagnostics support for the PF OpenWrt integration."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import PFOpenWrtConfigEntry
from .const import CONF_TOKEN

TO_REDACT = {CONF_TOKEN, "mac", "ip"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: PFOpenWrtConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry."""
    controller = entry.runtime_data
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": async_redact_data(dict(entry.options), TO_REDACT),
        },
        "devices": [
            async_redact_data(asdict(d), TO_REDACT)
            for d in controller.devices.values()
        ],
        "stations": [
            async_redact_data(asdict(s), TO_REDACT)
            for s in controller.stations.values()
        ],
        "total_clients": controller.total_clients,
    }
