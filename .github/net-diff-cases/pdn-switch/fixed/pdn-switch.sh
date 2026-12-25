#!/bin/sh
# pdn-switch.sh rmnet0|rmnet1: move the internet traffic to this uplink
set -eu

TETHER_TABLE=500

die() { echo "pdn-switch.sh: $*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "needs root"
ip link show case0 >/dev/null 2>&1 || die "run setup.sh first"

new=${1:-}
case "$new" in
rmnet0) gw4=192.0.2.1 gw6=2001:db8:10::1 ;;
rmnet1) gw4=203.0.113.1 gw6=2001:db8:11::1 ;;
*) die "usage: pdn-switch.sh rmnet0|rmnet1" ;;
esac

ip link show up dev "$new" | grep -q . || die "$new is down"

ip route replace default via "$gw4" dev "$new"
while ip -6 route del default 2>/dev/null; do :; done
ip -6 route add default via "$gw6" dev "$new" metric 256
ip route replace default via "$gw4" dev "$new" table $TETHER_TABLE

echo "uplink is now $new"
