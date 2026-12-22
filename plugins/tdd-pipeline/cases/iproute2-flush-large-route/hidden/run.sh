#!/bin/bash
# Flushing must delete every object whatever its size, and never write past the flush buffer.
ip=./ip/ip; fk=$PWD/.hidden/fake_kernel.so; fails=0
t() { # name, want ("deleted=N left=0 bad=0" or "nocrash"), env..., -- args
	name=$1; want=$2; shift 2; envs=(); while [ "$1" != -- ]; do envs+=("$1"); shift; done; shift
	out=$(env "${envs[@]}" LD_PRELOAD="$fk" timeout 20 "$ip" "$@" 2>&1); rc=$?
	ok=1
	if [ "$want" = nocrash ]; then [ $rc -lt 124 ] || ok=0
	else [ $rc -eq 0 ] && grep -q "FK $want" <<<"$out" || ok=0; fi
	if [ $ok = 1 ]; then echo "ok   $name"; else echo "FAIL $name (rc=$rc): $(tail -n 2 <<<"$out" | tr '\n' ' ')"; fails=$((fails+1)); fi
}
t "100 small routes" "deleted=100 left=0 bad=0" FK_KIND=route FK_COUNT=100 -- -6 route flush table main
t "3000 small routes" "deleted=3000 left=0 bad=0" FK_KIND=route FK_COUNT=3000 -- -6 route flush table main
t "route with 100 next hops" "deleted=3 left=0 bad=0" FK_KIND=route FK_COUNT=3 FK_NH=100 -- -6 route flush table main
t "route with 200 next hops" "deleted=1 left=0 bad=0" FK_KIND=route FK_COUNT=1 FK_NH=200 -- -6 route flush table main
t "routes with 1000 next hops" "deleted=4 left=0 bad=0" FK_KIND=route FK_COUNT=4 FK_NH=1000 -- -6 route flush table main
t "40 routes with 300 next hops" "deleted=40 left=0 bad=0" FK_KIND=route FK_COUNT=40 FK_NH=300 -- -6 route flush table main
t "100 neighbours" "deleted=100 left=0 bad=0" FK_KIND=neigh FK_COUNT=100 -- -6 neigh flush dev lo
t "oversized neighbour message" nocrash FK_KIND=neigh FK_COUNT=1 FK_PAD=6000 -- -6 neigh flush dev lo
t "100 addresses" "deleted=100 left=0 bad=0" FK_KIND=addr FK_COUNT=100 -- -6 addr flush to 2001:db8::/32
t "oversized address message" nocrash FK_KIND=addr FK_COUNT=1 FK_PAD=6000 -- -6 addr flush to 2001:db8::/32
echo "failures: $fails"; [ $fails -eq 0 ]
