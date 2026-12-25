#!/bin/sh
# shape.sh <rate> [interface]
set -eu

die() { echo "shape.sh: $*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "needs root"
ip link show case0 >/dev/null 2>&1 || die "run setup.sh first"
[ $# -ge 1 ] || die "usage: shape.sh <rate> [interface]"

RATE=$1
IFACE=${2:-}
. "$(dirname "$0")/shape.conf"

ip link show "$IFACE" >/dev/null 2>&1 || die "no interface $IFACE"

tc qdisc replace dev "$IFACE" root handle 1: tbf rate "$RATE" burst "$BURST" latency "$LATENCY"

tc qdisc del dev "$IFACE" clsact 2>/dev/null || true
tc qdisc add dev "$IFACE" clsact
tc filter add dev "$IFACE" ingress pref 10 protocol ip u32 match ip dport "$GTPU_PORT" 0xffff flowid 1:20
