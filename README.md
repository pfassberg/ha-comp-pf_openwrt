# PF OpenWrt for Home Assistant

Visualise your whole home network in Home Assistant: every OpenWrt device
(router / access point) and every wifi client, both **in total** and **per
access point** — in realtime.

A small agent on each OpenWrt device pushes live data to Home Assistant over a
plain TCP connection (newline-delimited JSON). **No MQTT, no cloud.** The
integration creates all entities itself.

> Status: **Fas 1 (MVP).** Core realtime pipeline, entities, discovery and the
> on-device agent are in place. Failed-connection events, per-client traffic,
> SSH-based install and a floor-plan view are on the roadmap below.

## Features

- 🔎 **Auto-discovery** of OpenWrt devices via mDNS (`_pf-openwrt._tcp`).
- 📶 **Per-client tracking** — a `device_tracker` per wifi client with the
  **access point it's connected to**, SSID, IP and live **signal strength**
  (updated every 5 s).
- 🔢 **Client counts** — connected clients **per access point** and a **total**
  across the whole network.
- 🖥️ **Device health** — CPU load, free memory and online/offline per OpenWrt.
- 📡 **Roaming aware** — a client that moves between APs stays a single entity;
  its "connected AP" just updates.
- 🆔 **Smart identity** — clients are keyed by MAC, except randomised MACs, which
  are keyed by DHCP hostname so they stay stable.
- 🔐 **Realtime push** over raw TCP (OpenWrt listens, HA connects), optional
  shared-token auth. No broker required.

## How it works

```
  Home Assistant                         OpenWrt device (each AP / router)
  ┌────────────────────┐   TCP connect    ┌─────────────────────────────────┐
  │ pf_openwrt          │ ───────────────▶ │ socat TCP-LISTEN:8919,fork       │
  │ (this integration)  │ ◀──NDJSON push── │  ├─ pf-openwrt-agent  (shell)    │
  │                     │   realtime       │  │   logread / ip monitor neigh  │
  └────────────────────┘                   │  └─ pf-openwrt-collect (ucode)   │
      mDNS discovery  ◀──  _pf-openwrt._tcp │        ubus: hostapd/iwinfo/...  │
                                            └─────────────────────────────────┘
```

See [docs/architecture.md](docs/architecture.md) and
[docs/protocol.md](docs/protocol.md) for details.

## Installation

Full steps in [docs/install.md](docs/install.md). In short:

**1. On each OpenWrt device** (as root):

```sh
wget -O- https://raw.githubusercontent.com/pfassberg/ha-comp-pf_openwrt/main/openwrt/install.sh | sh
```

It installs the agent and prints the **host, port and token**. (OpenWrt 24.10+
`apk` and older `opkg` are both supported.)

**2. In Home Assistant** — install via HACS (add this repo as a custom
*Integration*), restart, then either accept the **auto-discovered** device or add
it manually under *Settings → Devices & Services → Add Integration → PF
OpenWrt*. Add more OpenWrt devices any time via **Configure**.

## Entities

| Entity | Scope | Notes |
|--------|-------|-------|
| `sensor` Total wifi clients | whole network | sum across all APs |
| `sensor` Wifi clients | per OpenWrt | clients on that device |
| `sensor` Load / Free memory | per OpenWrt | CPU load (1 min), free RAM |
| `binary_sensor` Online | per OpenWrt | connectivity |
| `device_tracker` | per client | home/not_home + `connected_ap`, `ssid`, `ip`, `signal` |
| `sensor` Signal | per client | dBm, updated every 5 s |

## Dashboard

An example YAML dashboard (totals, per-AP, client list, signal) is in
[dashboards/pf_openwrt_dashboard.yaml](dashboards/pf_openwrt_dashboard.yaml).

## Roadmap

- **Fas 2**: failed/aborted connection events as HA events, per-client traffic,
  IP correlation surfaced on the tracker, install over SSH from the config flow,
  diagnostics, unit tests, HACS/hassfest CI.
- **Fas 3**: a floor-plan view (built-in *picture-elements*: AP icons with a live
  client-count number on a drawing of your home), and optionally a graphical
  network-topology card.

## Verifying the agent on the device

```sh
ucode -S /usr/libexec/pf-openwrt-collect snapshot   # should print a snapshot JSON line
logread | grep pf-openwrt                            # service logs
```

## License

MIT — see [LICENSE](LICENSE).
