#!/bin/sh
# clat.sh start <uplink> | stop
set -eu

DEV=clat4
TABLE=464
MARK=0x464
PREF=1000

die() { echo "clat.sh: $*" >&2; exit 1; }

load_firewall() {
	nft -f - <<EOF
table inet clat {
	chain forward {
		type filter hook forward priority 0; policy accept;
		oifname "$DEV" tcp flags syn tcp option maxseg size set 1360
	}
	chain output {
		type filter hook output priority 0; policy accept;
		oifname "$DEV" tcp flags syn tcp option maxseg size set 1360
	}
}
EOF
}

teardown() {
	ip link del "$DEV" 2>/dev/null || true
	for family in -4 -6; do
		ip $family route flush table $TABLE 2>/dev/null || true
	done
	for family in -4 -6; do
		ip $family rule del pref $PREF 2>/dev/null || true
	done
	nft delete table inet clat 2>/dev/null || true
}

start() {
	uplink=$1
	if ip link show "$DEV" >/dev/null 2>&1; then
		die "already started"
	fi
	trap teardown EXIT
	load_firewall
	src6=$(ip -6 -o addr show dev "$uplink" scope global 2>/dev/null | awk '{ sub("/.*", "", $4); print $4; exit }')
	[ -n "$src6" ] || die "no global IPv6 address on $uplink"

	ip link add "$DEV" type dummy
	ip link set "$DEV" mtu 1472 up
	ip addr add 192.0.0.4/32 dev "$DEV"
	ip route add default dev "$DEV" table $TABLE
	ip -6 route add 64:ff9b::/96 dev "$uplink" src "$src6" table $TABLE
	for family in -4 -6; do
		ip $family rule add pref $PREF fwmark $MARK lookup $TABLE
	done
	trap - EXIT
}

stop() {
	teardown
}

[ "$(id -u)" = 0 ] || die "needs root"
ip link show case0 >/dev/null 2>&1 || die "run setup.sh first"
case "${1:-}" in
start) [ $# -eq 2 ] || die "usage: clat.sh start <uplink>"; start "$2" ;;
stop) stop ;;
*) die "usage: clat.sh start <uplink> | stop" ;;
esac
