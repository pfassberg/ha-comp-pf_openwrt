"""Data models for the PF OpenWrt integration.

Two kinds of state live here:

* :class:`DeviceState` — one OpenWrt device (a router / access point).
* :class:`StationState` — one wifi client (STA), tracked globally across all
  OpenWrt devices so that roaming between APs updates a single entity instead of
  creating duplicates.

Station identity follows the user's rule: use the MAC address, except when the
MAC is locally administered / randomised, in which case fall back to the DHCP
hostname (``dhcp:<hostname>``) so the device stays stable across reconnects.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import time


def is_random_mac(mac: str) -> bool:
    """Return True if ``mac`` is locally administered (randomised).

    The second-least-significant bit of the first octet is the U/L bit; when set
    the address is locally administered, which is how clients advertise a
    randomised MAC.
    """
    try:
        first_octet = int(mac.split(":")[0], 16)
    except (ValueError, IndexError):
        return False
    return bool(first_octet & 0x02)


def compute_station_id(mac: str, hostname: str | None) -> str:
    """Compute the stable identity for a station.

    A universal (burned-in) MAC is stable, so it is used directly. A randomised
    MAC changes between sessions, so the DHCP hostname is preferred when known.
    """
    mac = mac.lower()
    if is_random_mac(mac) and hostname:
        return f"dhcp:{hostname.strip().lower()}"
    return mac


@dataclass(slots=True)
class IfaceTraffic:
    """Traffic counters for one network interface on a device."""

    iface: str
    rx_bytes: int = 0
    tx_bytes: int = 0
    rx_bps: float = 0.0  # average bits/s over the last interval
    tx_bps: float = 0.0
    ts: float = 0.0


@dataclass(slots=True)
class DeviceState:
    """State for a single OpenWrt device."""

    key: str
    host: str
    port: int
    name: str
    board: str | None = None
    mac: str | None = None
    online: bool = False
    load: list[float] | None = None  # [1m, 5m, 15m]
    mem_total: int | None = None
    mem_free: int | None = None
    uptime: int | None = None
    client_count: int = 0
    traffic: dict[str, IfaceTraffic] = field(default_factory=dict)

    @property
    def load_1m(self) -> float | None:
        """Return the 1-minute load average if known."""
        return self.load[0] if self.load else None


@dataclass(slots=True)
class StationState:
    """State for a single wifi client (STA), tracked globally."""

    station_id: str
    mac: str
    random_mac: bool
    hostname: str | None = None
    ip: str | None = None
    iface: str | None = None
    ssid: str | None = None
    security: str | None = None  # Open, OWE, WPA2, WPA3, ...
    signal: int | None = None
    rx_rate: float | None = None
    tx_rate: float | None = None
    rx_bytes: int | None = None
    tx_bytes: int | None = None
    connected: bool = False
    # Which OpenWrt device currently serves this station.
    ap_key: str | None = None
    ap_name: str | None = None
    last_seen: float = field(default_factory=time.time)

    @property
    def name(self) -> str:
        """Human-friendly name for the station."""
        if self.hostname:
            return self.hostname
        return self.mac
