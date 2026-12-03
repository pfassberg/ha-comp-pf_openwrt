# Installing PF OpenWrt

There are two parts: the **agent** on each OpenWrt device, and the
**integration** in Home Assistant.

## 1. Install the agent on each OpenWrt device

### Option A — one-liner from GitHub (no password typed into HA)

SSH into the device (or use LuCI's terminal) and run as root:

```sh
wget -O- https://raw.githubusercontent.com/pfassberg/ha-comp-pf_openwrt/main/openwrt/install.sh | sh
```

To choose your own token (otherwise a random one is generated and printed):

```sh
PF_TOKEN=my-shared-secret sh -c "$(wget -O- https://raw.githubusercontent.com/pfassberg/ha-comp-pf_openwrt/main/openwrt/install.sh)"
```

The installer prints the **host, port and token** at the end — note them for
Home Assistant.

What it does: installs `socat`, `ucode` (+ `ucode-mod-ubus`, `ucode-mod-fs`),
`rpcd-mod-iwinfo` and `ip-full` (via `apk` on OpenWrt 24.10+, else `opkg`);
installs the agent files; writes `/etc/config/pf-openwrt`; advertises the
service over mDNS (`umdns`); and starts a procd service.

### Option B — let Home Assistant install it over SSH

In the integration's config flow choose **"Install the agent over SSH"** and
enter the device's host and root password. Home Assistant runs the same install
steps for you and reads back the token automatically. The password is used only
for the install and is not stored. (Requires the device to have internet access
to fetch the install script.)

### Verify the agent

```sh
logread | grep pf-openwrt           # service logs
nc <device-ip> 8919                 # should print hello + snapshot (if no token)
```

## 2. Add the integration in Home Assistant

### Via HACS

1. HACS → Integrations → (⋮) → **Custom repositories**.
2. Add `https://github.com/pfassberg/ha-comp-pf_openwrt` as category
   **Integration**.
3. Install **PF OpenWrt**, then restart Home Assistant.

### Manual

Copy `custom_components/pf_openwrt/` into your HA `config/custom_components/`
directory and restart.

### Configure

- Devices advertising over mDNS are **discovered automatically** — confirm them
  and enter the token.
- Or add one manually: Settings → Devices & Services → **Add Integration** →
  *PF OpenWrt* → enter host, port (`8919`) and token.
- Add more OpenWrt devices later via the integration's **Configure** button.

## Configuration on the device

Edit `/etc/config/pf-openwrt` and `/etc/init.d/pf-openwrt reload`:

```
config pf-openwrt 'main'
	option enabled '1'
	option port '8919'
	option token 'my-shared-secret'
	option signal_interval '5'    # seconds between signal updates
	option stats_interval '30'    # seconds between cpu/mem updates
```

## Tokens and reinstalling

Reinstalling the agent **keeps the existing token** — a fresh `install.sh` run
only generates a new token when none is configured yet, or when you pass
`PF_TOKEN`. So a reinstall normally needs no change in Home Assistant.

To set a specific token: `PF_TOKEN=my-secret sh install.sh` (or via the env on
the one-liner). To see the current token on the device:

```sh
uci get pf-openwrt.main.token
```

**Updating the token in Home Assistant** (if you changed it on the device):
Settings → Devices & Services → **PF OpenWrt → Configure → Edit a device**, pick
the device and enter the new token. Home Assistant reconnects automatically.

## Uninstall

```sh
wget -O- https://raw.githubusercontent.com/pfassberg/ha-comp-pf_openwrt/main/openwrt/uninstall.sh | sh
```
