#!/bin/sh
# Remove the PF OpenWrt agent. Run as root on the OpenWrt device.
set -u

say() { echo "[pf-openwrt] $*"; }

if [ -x /etc/init.d/pf-openwrt ]; then
	/etc/init.d/pf-openwrt stop 2>/dev/null
	/etc/init.d/pf-openwrt disable 2>/dev/null
fi

# Remove the dnsmasq dhcp-script hook if it is ours, then restart dnsmasq.
HOOK=/usr/libexec/pf-openwrt-dhcp-event
if [ "$(uci -q get dhcp.@dnsmasq[0].dhcpscript 2>/dev/null)" = "$HOOK" ]; then
	uci -q delete dhcp.@dnsmasq[0].dhcpscript
	uci commit dhcp
	/etc/init.d/dnsmasq restart 2>/dev/null \
		|| /etc/init.d/dnsmasq reload 2>/dev/null || true
fi

rm -f /usr/sbin/pf-openwrt-agent
rm -f /usr/libexec/pf-openwrt-collect
rm -f /usr/libexec/pf-openwrt-dhcp-event
rm -f /etc/init.d/pf-openwrt
rm -f /etc/umdns/pf-openwrt.json
rm -f /etc/config/pf-openwrt

if [ -x /etc/init.d/umdns ]; then
	/etc/init.d/umdns restart 2>/dev/null || true
fi

say "removed. Installed packages (socat, ucode-*, ip-full, rpcd-mod-iwinfo) were kept."
