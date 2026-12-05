#!/bin/sh
# PF OpenWrt agent installer.
#
# Run directly on an OpenWrt device as root. Two ways:
#
#   wget -O- https://raw.githubusercontent.com/pfassberg/ha-comp-pf_openwrt/main/openwrt/install.sh | sh
#   # or, with a chosen token:
#   PF_TOKEN=mysecret sh install.sh
#
# Environment overrides:
#   PF_RAW_BASE   base URL for raw files (default: GitHub main/openwrt)
#   PF_SRC_DIR    copy files from this local dir instead of downloading
#   PF_TOKEN      use this token (default: generate a random one)
#   PF_PORT       listen port (default: 8919)
#   PF_NO_TOKEN=1 disable token auth entirely
set -eu

PF_RAW_BASE="${PF_RAW_BASE:-https://raw.githubusercontent.com/pfassberg/ha-comp-pf_openwrt/main/openwrt}"
PF_PORT="${PF_PORT:-8919}"
PF_SRC_DIR="${PF_SRC_DIR:-}"

say() { echo "[pf-openwrt] $*"; }
die() { echo "[pf-openwrt] ERROR: $*" >&2; exit 1; }

[ "$(id -u 2>/dev/null || echo 0)" = "0" ] || die "must run as root"

# --- package manager (OpenWrt 24.10+ uses apk, older uses opkg) -------------
if command -v apk >/dev/null 2>&1; then
	PKG_UPDATE="apk update"
	pkg_install() { apk add --no-cache "$@"; }
	pkg_has() { apk info -e "$1" >/dev/null 2>&1; }
elif command -v opkg >/dev/null 2>&1; then
	PKG_UPDATE="opkg update"
	pkg_install() { opkg install "$@"; }
	pkg_has() { opkg list-installed 2>/dev/null | grep -q "^$1 "; }
else
	die "no apk or opkg found"
fi

DEPS="socat ucode ucode-mod-ubus ucode-mod-fs rpcd-mod-iwinfo ip-full"
MISSING=""
for p in $DEPS; do
	pkg_has "$p" || MISSING="$MISSING $p"
done
if [ -n "$MISSING" ]; then
	say "installing packages:$MISSING"
	$PKG_UPDATE || say "warning: package index update failed, continuing"
	# shellcheck disable=SC2086
	pkg_install $MISSING || die "package install failed"
else
	say "all packages already present"
fi

# --- fetch a file (local copy or download) ----------------------------------
fetch() {
	# $1 = source basename, $2 = destination path
	if [ -n "$PF_SRC_DIR" ] && [ -f "$PF_SRC_DIR/$1" ]; then
		cp "$PF_SRC_DIR/$1" "$2"
	elif command -v wget >/dev/null 2>&1; then
		wget -q -O "$2" "$PF_RAW_BASE/$1" || die "download failed: $1"
	elif command -v curl >/dev/null 2>&1; then
		curl -fsSL -o "$2" "$PF_RAW_BASE/$1" || die "download failed: $1"
	else
		die "need wget or curl to download $1"
	fi
}

say "installing agent files"
mkdir -p /usr/libexec
fetch pf-openwrt-agent      /usr/sbin/pf-openwrt-agent
fetch pf-openwrt-collect    /usr/libexec/pf-openwrt-collect
fetch pf-openwrt-dhcp-event /usr/libexec/pf-openwrt-dhcp-event
fetch pf-openwrt.init       /etc/init.d/pf-openwrt
chmod +x /usr/sbin/pf-openwrt-agent /usr/libexec/pf-openwrt-collect \
	/usr/libexec/pf-openwrt-dhcp-event /etc/init.d/pf-openwrt

# --- realtime DHCP lease hook (dnsmasq dhcp-script) -------------------------
# Lets Home Assistant learn a client's MAC -> hostname the instant dnsmasq issues
# the lease, which is what keeps a randomised-MAC client's identity stable. Only
# the DHCP-serving router(s) ever fire it; on a dumb AP it is simply never called.
HOOK=/usr/libexec/pf-openwrt-dhcp-event
if uci -q get dhcp.@dnsmasq[0] >/dev/null 2>&1; then
	CUR=$(uci -q get dhcp.@dnsmasq[0].dhcpscript || true)
	if [ "$CUR" = "$HOOK" ]; then
		say "realtime DHCP lease hook already configured"
	elif [ -z "$CUR" ]; then
		uci set dhcp.@dnsmasq[0].dhcpscript="$HOOK"
		uci commit dhcp
		/etc/init.d/dnsmasq restart 2>/dev/null \
			|| /etc/init.d/dnsmasq reload 2>/dev/null || true
		say "enabled realtime DHCP lease hook (dnsmasq dhcp-script)"
	else
		say "note: dnsmasq dhcpscript already set to '$CUR'; leaving it untouched."
		say "      to keep realtime leases, call $HOOK from that script."
	fi
else
	say "note: no dnsmasq section found; realtime lease hook skipped"
fi

# --- uci config -------------------------------------------------------------
if [ ! -f /etc/config/pf-openwrt ]; then
	touch /etc/config/pf-openwrt
	uci set pf-openwrt.main=pf-openwrt
	uci set pf-openwrt.main.enabled='1'
	uci set pf-openwrt.main.signal_interval='5'
	uci set pf-openwrt.main.stats_interval='30'
fi
uci set pf-openwrt.main.port="$PF_PORT"

# Token selection. On a reinstall, keep the existing token so Home Assistant
# does not need reconfiguring; only generate a new one if none exists. An
# explicit PF_TOKEN always wins; PF_NO_TOKEN=1 disables auth.
EXISTING_TOKEN=$(uci -q get pf-openwrt.main.token 2>/dev/null || true)
if [ "${PF_NO_TOKEN:-0}" = "1" ]; then
	TOKEN=""
	TOKEN_SOURCE="disabled"
elif [ -n "${PF_TOKEN:-}" ]; then
	TOKEN="$PF_TOKEN"
	TOKEN_SOURCE="provided"
elif [ -n "$EXISTING_TOKEN" ]; then
	TOKEN="$EXISTING_TOKEN"
	TOKEN_SOURCE="kept"
else
	TOKEN=$(tr -dc 'a-zA-Z0-9' </dev/urandom 2>/dev/null | head -c 24)
	TOKEN_SOURCE="generated"
fi
uci set pf-openwrt.main.token="$TOKEN"
uci commit pf-openwrt

# --- mDNS advertisement via umdns -------------------------------------------
HOSTNAME=$(uci get system.@system[0].hostname 2>/dev/null || cat /proc/sys/kernel/hostname)
mkdir -p /etc/umdns
cat >/etc/umdns/pf-openwrt.json <<EOF
{
	"pf-openwrt": {
		"service": "_pf-openwrt._tcp",
		"port": $PF_PORT,
		"txt": ["name=$HOSTNAME", "ver=1"]
	}
}
EOF
if [ -x /etc/init.d/umdns ]; then
	/etc/init.d/umdns enable 2>/dev/null || true
	/etc/init.d/umdns restart 2>/dev/null || true
else
	say "note: umdns not installed; install it for mDNS discovery (apk/opkg add umdns)"
fi

# --- enable + start ---------------------------------------------------------
# A pre-0.4.3 agent reboots the router when it is torn down: its cleanup ran
# `kill 0` from procd's process group (pgid 1), which SIGTERMs pid 1. SIGKILL any
# running agent first (SIGKILL cannot be trapped, so that buggy cleanup never
# fires) so the switch to the fixed agent does not trigger one last reboot.
for p in $(pgrep -f /usr/sbin/pf-openwrt-agent 2>/dev/null); do
	kill -9 "$p" 2>/dev/null || true
done

/etc/init.d/pf-openwrt enable
/etc/init.d/pf-openwrt restart

say "done."
say "port:  $PF_PORT"
if [ -n "$TOKEN" ]; then
	if [ "$TOKEN_SOURCE" = "kept" ]; then
		say "token: $TOKEN (unchanged from the previous install -- no need to update Home Assistant)"
	else
		say "token: $TOKEN"
		say "Enter this host, port and token in the Home Assistant PF OpenWrt integration."
	fi
else
	say "token auth disabled."
fi
