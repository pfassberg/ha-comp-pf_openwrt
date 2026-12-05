# PF OpenWrt agent protocol

The OpenWrt agent and the Home Assistant integration speak a simple line-based
protocol: **newline-delimited JSON (NDJSON)** over a raw TCP connection.

- The **OpenWrt device is the TCP listener** (default port `8919`).
- **Home Assistant is the client** and opens a persistent connection. It
  reconnects with backoff if the connection drops.
- One JSON object per line (`\n`-terminated). Lines never interleave (the agent
  funnels all producers through a single writer).

## Handshake

1. HA connects.
2. If a token is configured, HA sends **one** line first:
   ```json
   {"cmd":"auth","token":"<shared-secret>"}
   ```
   The agent validates it; on mismatch it sends `{"t":"error","error":"auth"}`
   and closes.
3. The agent sends `hello`, then `snapshot`, then streams events.

## Messages (OpenWrt → HA)

Every message has a type field `t`. Timestamps `ts` are Unix seconds.

| `t`              | Fields | Meaning |
|------------------|--------|---------|
| `hello`          | `ver`, `host`, `board`, `release`, `mac`, `ifaces[]` | Device identity (sent once on connect). `mac` becomes the stable device key. |
| `snapshot`       | `stations[]`, `counts{total, per_iface}` | Full current state. `stations[]` items: `mac`, `iface`, `ssid`, `security`, `hostname`, `ip`, `signal`. |
| `sta_connect`    | `mac`, `iface`, `ssid`, `hostname`, `ts` | A client associated. |
| `sta_disconnect` | `mac`, `reason?`, `ts` | A client left. |
| `sta_fail`       | `mac`, `kind`, `ts` | A failed/aborted attempt (`auth_failed`, `handshake_failed`, `deauthenticated`). |
| `sta_signal`     | `mac`, `iface`, `ssid`, `security`, `hostname`, `signal`, `rx_rate`, `tx_rate`, `rx_bytes`, `tx_bytes`, `ts` | Per-client signal (dBm), rates (Mbit/s), cumulative bytes and metadata. Sent every `signal_interval` s (default 5). Also re-enriches ssid/security/hostname for freshly connected clients. |
| `iface_traffic`  | `ifaces[]`, `ts` | Per-interface octet counters. `ifaces[]` items: `name`, `rx_bytes`, `tx_bytes`. Home Assistant derives average bits/s from the delta. Every `traffic_interval` s (default 5). |
| `neigh`          | `ip`, `mac`, `state`, `ts` | IP ↔ MAC from `ip monitor neigh`. Correlates a client's IP address. |
| `leases`         | `leases[]`, `ts` | DHCP lease table from the lease-holding router. `leases[]` items: `mac`, `hostname`, `ip`. Home Assistant builds a global MAC → hostname map from this so a randomised-MAC client resolves to its stable `dhcp:<host>` identity even on a lease-less AP. Sent on connect (full table), on every lease change in real time (via the dnsmasq `dhcp-script` hook, carried through `logread`), and as a slow periodic reconciliation. A single-lease push may carry `hostname: null` (IP-only update). |
| `stats`          | `load[3]`, `mem_total`, `mem_free`, `uptime`, `ts` | CPU load (1/5/15 min), memory (bytes), uptime (s). Every `stats_interval` s. |
| `ping`           | — | Keepalive (every 30 s). |

`security` is a friendly label derived from the interface's `encryption`
(`Open`, `OWE`, `WPA2`, `WPA3`, `WPA2/WPA3`, `WPA2-Enterprise`, …).
| `error`          | `error` | A fatal problem (e.g. `auth`). The agent then closes. |

## Station identity

A client (STA) is identified by its MAC address, **except** when the MAC is
locally administered / randomised (the `0x02` bit of the first octet is set). In
that case the DHCP hostname is used instead, as `dhcp:<hostname>`, so the client
stays stable across reconnects. The integration computes this; the agent just
reports `mac` and `hostname`.

## Roaming

When a client moves between access points, the new AP sends `sta_connect` and
the old AP sends `sta_disconnect`. The integration keeps a single global station
record and updates which AP currently serves it; a `sta_disconnect` from an AP
that no longer owns the client is ignored, preventing flapping during a roam.

## Example session

```
→ {"cmd":"auth","token":"s3cr3t"}
← {"t":"hello","ver":1,"host":"ap-livingroom","board":"GL.iNet GL-MT6000","mac":"aa:bb:cc:00:11:22","ifaces":["wlan0","wlan1"]}
← {"t":"snapshot","stations":[{"mac":"00:11:22:33:44:55","iface":"wlan0","ssid":"Home","hostname":"nas","ip":"192.168.1.10","signal":-48}],"counts":{"total":1,"per_iface":{"wlan0":1,"wlan1":0}}}
← {"t":"sta_signal","mac":"00:11:22:33:44:55","signal":-49,"rx_rate":866.7,"tx_rate":780.0,"ts":1733250000}
← {"t":"sta_connect","mac":"a2:f1:9c:aa:bb:cc","iface":"wlan1","ssid":"Home","hostname":"pixel","ts":1733250005}
← {"t":"stats","load":[0.12,0.08,0.05],"mem_total":1033060352,"mem_free":812345344,"uptime":84211,"ts":1733250010}
```
