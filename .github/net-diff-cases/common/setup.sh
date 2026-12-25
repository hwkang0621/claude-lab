#!/bin/sh
# Builds the starting state, including what other programs on the device have set up.
# Run it once, as root, in an empty network namespace.
set -eu

[ "$(id -u)" = 0 ] || { echo "setup.sh: needs root" >&2; exit 1; }
if ip -o link show up | grep -qv ': lo:'; then
	echo "setup.sh: not an empty network namespace" >&2
	exit 1
fi

for s in all default; do
	echo 0 > /proc/sys/net/ipv6/conf/$s/accept_dad
	echo 1 > /proc/sys/net/ipv6/conf/$s/forwarding
done
echo 1 > /proc/sys/net/ipv4/ip_forward

# ---- interfaces
ip link set lo up
for dev in case0 rmnet0 rmnet1 lan0 wlan0 vpn0; do
	ip link add "$dev" type dummy
done
for dev in rmnet0 rmnet1 lan0 vpn0; do
	ip link set "$dev" up
done
ip addr add 192.0.2.2/30 dev rmnet0
ip addr add 203.0.113.2/30 dev rmnet1
ip addr add 192.168.10.1/24 dev lan0
ip addr add 198.51.100.2/32 dev vpn0
ip -6 addr add 2001:db8:10::2/64 dev rmnet0
ip -6 addr add 2001:db8:11::2/64 dev rmnet1
ip -6 addr add 2001:db8:a::1/64 dev lan0

# ---- default routes, and the table for tethered clients
ip route add default via 192.0.2.1 dev rmnet0
ip -6 route add default via 2001:db8:10::1 dev rmnet0 metric 256
ip route add 192.168.10.0/24 dev lan0 table 500
ip route add default via 192.0.2.1 dev rmnet0 table 500
ip rule add pref 1500 iif lan0 lookup 500

# ---- vpn-agent: one rule and one table for each app
i=1
while [ $i -le 24 ]; do
	ip route add 10.$i.0.0/16 dev vpn0 table $((200 + i))
	ip rule add pref $((2000 + i)) fwmark $((8192 + i)) lookup $((200 + i))
	if [ $((i % 3)) = 0 ]; then
		ip -6 route add 2001:db8:f$i::/64 dev vpn0 table $((200 + i))
		ip -6 rule add pref $((2000 + i)) fwmark $((8192 + i)) lookup $((200 + i))
	fi
	i=$((i + 1))
done

# ---- firewalld-like base firewall, vpn-agent and tethering
{
	echo 'table inet firewall {'
	echo '	chain input {'
	echo '		type filter hook input priority 0; policy accept;'
	i=0
	while [ $i -lt 20 ]; do
		echo "		iifname \"lan0\" tcp dport $((8000 + i * 10)) accept"
		i=$((i + 1))
	done
	echo '	}'
	echo '	chain forward {'
	echo '		type filter hook forward priority 0; policy accept;'
	i=0
	while [ $i -lt 12 ]; do
		echo "		ip daddr 10.$((i + 100)).0.0/16 drop"
		i=$((i + 1))
	done
	echo '	}'
	echo '}'
} | nft -f -
nft -f - <<EOF
table inet appfw_vpn {
	chain output {
		type filter hook output priority 5; policy accept;
		oifname "vpn0" udp dport 53 accept
		oifname "vpn0" tcp dport 25 drop
	}
}
table ip nat_lan {
	chain postrouting {
		type nat hook postrouting priority 100; policy accept;
		ip saddr 192.168.10.0/24 oifname "rmnet*" masquerade
	}
}
EOF

# ---- qos-agent: classes on lan0, one ingress filter on each uplink
tc qdisc add dev lan0 root handle 1: htb default 30 r2q 1000
for c in 10 20 30; do
	tc class add dev lan0 parent 1: classid 1:$c htb rate ${c}mbit
done
for dev in rmnet0 rmnet1; do
	tc qdisc add dev "$dev" clsact
	tc filter add dev "$dev" ingress pref 100 protocol ip u32 match ip dport 5060 0xffff flowid 1:10
done
