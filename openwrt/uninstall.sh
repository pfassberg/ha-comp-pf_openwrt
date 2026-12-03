#!/bin/sh
# Remove the PF OpenWrt agent. Run as root on the OpenWrt device.
set -u

say() { echo "[pf-openwrt] $*"; }

if [ -x /etc/init.d/pf-openwrt ]; then
	/etc/init.d/pf-openwrt stop 2>/dev/null
	/etc/init.d/pf-openwrt disable 2>/dev/null
fi

rm -f /usr/sbin/pf-openwrt-agent
rm -f /usr/libexec/pf-openwrt-collect
rm -f /etc/init.d/pf-openwrt
rm -f /etc/umdns/pf-openwrt.json
rm -f /etc/config/pf-openwrt

if [ -x /etc/init.d/umdns ]; then
	/etc/init.d/umdns restart 2>/dev/null || true
fi

say "removed. Installed packages (socat, ucode-*, ip-full, rpcd-mod-iwinfo) were kept."
