# Architecture

```
  Home Assistant                              OpenWrt device (each AP / router)
  ┌───────────────────────────┐  TCP connect  ┌──────────────────────────────────┐
  │ custom_components/pf_openwrt│ ───────────▶ │ socat TCP-LISTEN:8919,fork        │
  │                            │               │   └─ EXEC: pf-openwrt-agent (sh)  │
  │ PFOpenWrtController        │ ◀──NDJSON──── │        │ logread -f  (events)     │
  │  ├─ DeviceConnection (×N)  │  push,realtime│        │ ip monitor neigh         │
  │  └─ station registry (1)   │               │        └ pf-openwrt-collect (ucode)│
  │ entities (sensor/tracker/…)│               │             ubus: wireless/hostapd/│
  └───────────────────────────┘               │                   iwinfo/system    │
      zeroconf (mDNS)  ◀────── _pf-openwrt._tcp (umdns) ──────────────────────────┘
```

## Home Assistant side

- **One config entry** manages **all** OpenWrt devices (a "hub of hubs"). This
  gives a single place for the total-client count and for tracking a client as
  it roams between APs.
- `PFOpenWrtController` owns one `DeviceConnection` per OpenWrt device and a
  single **global station registry**.
- `DeviceConnection` is an `asyncio` TCP client that reads NDJSON, updates shared
  state and notifies entities via the dispatcher. It reconnects with exponential
  backoff (2 → 60 s).
- Entities are created dynamically as devices and stations appear:
  - per OpenWrt device: client-count sensor, load sensor, free-memory sensor,
    online binary_sensor;
  - global: total-clients sensor;
  - per client: a `device_tracker` (home/not_home + attributes) and a signal
    sensor.
- Each OpenWrt device is an HA *device*; each client is its own HA *device*
  linked (`via_device`) to the AP currently serving it.

## OpenWrt side

The agent is deliberately split so no long-lived event loop runs in `ucode`
(which has a known uloop/`fs.popen` child-reaping pitfall):

- **`pf-openwrt-agent`** (POSIX shell, run per-connection by `socat`) owns the
  streaming: it tails `logread -f` and `ip monitor neigh`, polls on a timer, and
  funnels everything through a single FIFO so lines never interleave.
- **`pf-openwrt-collect`** (ucode, short-lived) does one ubus collection pass
  (hello / snapshot / signals / stats) and exits. It only uses the `ubus` and
  `fs` modules.

See [protocol.md](protocol.md) for the wire format.
