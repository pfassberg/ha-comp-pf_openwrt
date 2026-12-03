# PF OpenWrt for Home Assistant

Visualise your whole home network in Home Assistant: every OpenWrt device
(router / access point) and every wifi client, both **in total** and **per
access point** — in realtime.

A small agent on each OpenWrt device pushes live data to Home Assistant over a
plain TCP connection (newline-delimited JSON). **No MQTT, no cloud.** The
integration creates all entities itself.

> Status: **Fas 3.** Realtime pipeline, entities, discovery and the on-device
> agent are in place, plus wifi connect/disconnect/**failed** events, per-client
> security (WPA2/WPA3/OWE…), per-interface and **per-client** traffic,
> SSH-based install, and a **floor-plan view**.

## Features

- 🔎 **Auto-discovery** of OpenWrt devices via mDNS (`_pf-openwrt._tcp`).
- 📶 **Per-client tracking** — a `device_tracker` per wifi client with the
  **access point it's connected to**, SSID, **security** (WPA2/WPA3/OWE/Open…),
  IP, rates and live **signal strength** (updated every 5 s).
- 🔢 **Client counts** — connected clients **per access point** and a **total**
  across the whole network.
- 🚪 **Connect / disconnect / failed events** — an `event` entity per AP (and HA
  bus events) for associations, drops and **failed/aborted** attempts.
- 🔀 **Per-interface traffic** — in/out octets and average bits/s per interface,
  every 5 s.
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
| `sensor` `<iface>` RX/TX, RX/TX rate | per interface | octets (total) + average bit/s, every 5 s |
| `binary_sensor` Online | per OpenWrt | connectivity |
| `event` Wifi events | per OpenWrt | `connected` / `disconnected` / `failed` |
| `device_tracker` | per client | home/not_home + `connected_ap`, `ssid`, `security`, `ip`, `signal`, `rx_rate`, `tx_rate` |
| `sensor` Signal | per client | dBm, updated every 5 s |
| `sensor` Download / Upload | per client | cumulative bytes (total_increasing) |

Wifi events are also fired on the HA bus as `pf_openwrt_wifi_event` for
automations.

## Dashboard

An example YAML dashboard (totals, per-AP, client list, signal) is in
[dashboards/pf_openwrt_dashboard.yaml](dashboards/pf_openwrt_dashboard.yaml).

## Floor plan

A built-in *picture-elements* floor-plan view (AP markers with a live
client-count number on a drawing of your home) is in
[`dashboards/pf_openwrt_floorplan.yaml`](dashboards/pf_openwrt_floorplan.yaml);
see [docs/floorplan.md](docs/floorplan.md).

## Roadmap

- **Fas 2** (done): wifi connect/disconnect/**failed** events, per-client
  **security**, **per-interface traffic** (octets + bit/s), IP correlation on the
  tracker, **install over SSH**, diagnostics, HACS/hassfest CI.
- **Fas 3** (done): **floor-plan view** (picture-elements), **per-client
  cumulative traffic** (download/upload bytes).
- **Later**: a graphical network-topology card (custom frontend), per-SSID
  breakdowns, long-term statistics tuning.

## Verifying the agent on the device

```sh
ucode -S /usr/libexec/pf-openwrt-collect snapshot   # should print a snapshot JSON line
logread | grep pf-openwrt                            # service logs
```

## License

MIT — see [LICENSE](LICENSE).
