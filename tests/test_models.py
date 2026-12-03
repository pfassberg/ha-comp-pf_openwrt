"""Unit tests for station identity (pure Python, no Home Assistant needed).

Run with: python -m pytest tests/ -q
"""

import os
import sys

sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(__file__), "..", "custom_components", "pf_openwrt"
    ),
)

from models import compute_station_id, is_random_mac  # noqa: E402


def test_universal_mac_is_not_random():
    assert is_random_mac("00:11:22:33:44:55") is False
    assert is_random_mac("3c:84:6a:00:11:22") is False


def test_locally_administered_mac_is_random():
    # 0x02 bit of the first octet set -> randomised.
    assert is_random_mac("a2:bb:cc:dd:ee:ff") is True
    assert is_random_mac("DA:11:22:33:44:55") is True


def test_identity_uses_mac_for_universal():
    assert (
        compute_station_id("00:11:22:33:44:55", "nas") == "00:11:22:33:44:55"
    )


def test_identity_uses_hostname_for_random_mac():
    assert compute_station_id("A2:BB:CC:DD:EE:FF", "Pixel") == "dhcp:pixel"


def test_identity_falls_back_to_mac_when_random_without_hostname():
    assert compute_station_id("a2:bb:cc:dd:ee:ff", None) == "a2:bb:cc:dd:ee:ff"


def test_malformed_mac_is_not_random():
    assert is_random_mac("not-a-mac") is False
