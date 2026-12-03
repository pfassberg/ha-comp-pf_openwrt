# PF OpenWrt

Realtime visualisation of your OpenWrt network in Home Assistant — every access
point and every wifi client, in total and per AP. A tiny on-device agent pushes
live data over plain TCP (no MQTT, no cloud). Clients are tracked with their
connected AP and signal strength (updated every 5 s), roaming-aware, and keyed by
MAC (or DHCP hostname for randomised MACs).

Install the agent on each OpenWrt device with a one-line `wget | sh`, then add
the integration here. Devices are auto-discovered over mDNS.
