#!/bin/sh
# net-state.sh: print the network state of this board. Reads only, changes no setting.
#
# Usage: sh net-state.sh <name>...      (names: help version link addr route rule rmnet tc nft iptables clat bpf all)
#
# Runs on the board with any POSIX sh, BusyBox included. net_state.py feeds it over adb on stdin; on a serial
# console you can run it by hand. It takes names only, never command text. SPEC-005 describes the output.
#
# Three optional settings come from variables that the gate sets after checking them:
#   NET_STATE_CLAT_IFACES  interface name patterns   NET_STATE_CLAT_PROCS  process names
#   NET_STATE_BPF_MAPS     pinned maps under /sys/fs/bpf/

PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
LC_ALL=C
export PATH LC_ALL
set -f

ALL="version link addr route rule rmnet tc nft iptables clat bpf"
CLAT_IFACES=${NET_STATE_CLAT_IFACES-"v4-* clat*"}
CLAT_PROCS=${NET_STATE_CLAT_PROCS-"clatd tayga"}
BPF_MAPS=${NET_STATE_BPF_MAPS-}
MAX_LINES=2000
LIMIT=''
rc=0

# locate <tool>: its full path in $tool. Some BusyBox shells run their own applet even when the full program is
# installed, so a bare name could quietly pick the poorer ip or tc.
locate() {
  for dir in /usr/local/sbin /usr/local/bin /usr/sbin /usr/bin /sbin /bin; do
    tool=$dir/$1
    [ -x "$tool" ] && [ ! -d "$tool" ] && return 0
  done
  tool=$1
  command -v "$1" >/dev/null 2>&1
}

# Newer timeout takes "timeout 5 cmd", BusyBox before 1.30 "timeout -t 5 cmd"; without either there is no limit.
find_timeout() {
  if timeout 5 true >/dev/null 2>&1 </dev/null; then LIMIT="timeout 5"
  elif timeout -t 5 true >/dev/null 2>&1 </dev/null; then LIMIT="timeout -t 5"
  fi
}

# capture <command...>: output and errors in $out, exit code in $status.
capture() {
  locate "$1"
  shift
  set -- "$tool" "$@"
  out=$($LIMIT "$@" 2>&1 </dev/null)
  status=$?
}

first_line() { printf '%s\n' "$out" | sed -n '/./{p;q;}'; }

print_out() {
  if [ -z "$out" ]; then echo "[empty]"; return; fi
  lines=$(printf '%s\n' "$out" | wc -l)
  if [ "$lines" -gt "$MAX_LINES" ]; then
    printf '%s\n' "$out" | sed "${MAX_LINES}q"
    echo "[truncated $((lines - MAX_LINES))]"
  else
    printf '%s\n' "$out"
  fi
}

# Say why a command gave nothing usable. The state behind it stays unknown, so the exit code becomes 1.
print_failure() {
  rc=1
  case $out in
    *"ermission denied"* | *"peration not permitted"* | *"must be root"* | *"equires root"*) echo "[denied]" ;;
    *) echo "[failed rc=$status] $(first_line)" ;;
  esac
}

missing() { rc=1; echo "[missing] $1"; }

# show <command...>: one command, its output or the reason there is none.
show() {
  echo "\$ $*"
  locate "$1" || { missing "$1"; return; }
  capture "$@"
  if [ "$status" -eq 0 ]; then print_out; else print_failure; fi
}

# show_detail "<detailed command>" "<basic command>": BusyBox ip and tc refuse -d and -s, so ask again without them.
show_detail() {
  detailed=$1 basic=$2
  # shellcheck disable=SC2086  # fixed command text plus interface names from /sys, split on purpose
  set -- $detailed
  if locate "$1"; then
    capture "$@"
    case $status:$out in
      0:*) ;;
      *"ermission denied"* | *"peration not permitted"*) ;;
      *)
        # shellcheck disable=SC2086
        set -- $basic
        capture "$@"
        if [ "$status" -eq 0 ]; then
          echo "\$ $*"; echo "[basic]"; print_out
          return
        fi
        ;;
    esac
    echo "\$ $*"
    if [ "$status" -eq 0 ]; then print_out; else print_failure; fi
  else
    echo "\$ $detailed"; missing "$1"
  fi
}

interfaces() {
  # shellcheck disable=SC2045  # interface names hold no spaces
  for i in $(ls /sys/class/net 2>/dev/null); do
    [ -d "/sys/class/net/$i" ] && echo "$i"
  done
}

read_version() {
  show uname -r
  for query in "ip -V" "tc -V" "nft --version" "iptables --version" "bpftool version"; do
    # shellcheck disable=SC2086
    set -- $query
    echo "\$ $query"
    if ! locate "$1"; then missing "$1"; continue; fi
    capture "$@"
    case $out in
      *BusyBox*) printf '%s\n' "$out" | sed -n '/BusyBox/{p;q;}' ;;
      *) if [ "$status" -eq 0 ]; then print_out; else print_failure; fi ;;
    esac
  done
}

read_link() { show_detail "ip -d -s link show" "ip link show"; }
read_addr() { show ip addr show; }
read_route() { show ip route show table all; show ip -6 route show table all; }
read_rule() { show ip rule show; show ip -6 rule show; }

read_rmnet() {
  echo "\$ ip -d link show type rmnet"
  locate ip || { missing ip; return; }
  capture ip -d link show type rmnet
  if [ "$status" -eq 0 ]; then print_out; return; fi
  # No "type" filter (BusyBox): the names are all we can see, not the mux numbers.
  case $out in *BusyBox* | *"nvalid"* | *"nrecognized"* | *"arbage"* | *"either"*) ;; *) print_failure; return ;; esac
  echo "[basic]"
  found=''
  for i in $(interfaces); do
    case $i in *rmnet*) capture ip link show dev "$i"; print_out; found=1 ;; esac
  done
  [ -n "$found" ] || echo "[empty]"
}

read_tc() {
  show_detail "tc -s qdisc show" "tc qdisc show"
  locate tc || return
  no_class='' no_filter=''
  for i in $(interfaces); do
    capture tc class show dev "$i"
    if [ "$status" -eq 0 ] && [ -z "$out" ]; then no_class="$no_class $i"
    else show_detail "tc -s class show dev $i" "tc class show dev $i"; fi
    capture tc filter show dev "$i"
    if [ "$status" -eq 0 ] && [ -z "$out" ]; then no_filter="$no_filter $i"
    else show_detail "tc -s filter show dev $i" "tc filter show dev $i"; fi
    # Asking for a hook that is not there is an error, so look at the qdiscs first.
    capture tc qdisc show dev "$i"
    case $out in
      *clsact*) hooks="ingress egress" ;;
      *"qdisc ingress"*) hooks=ingress ;;
      *) hooks='' ;;
    esac
    for hook in $hooks; do show_detail "tc -s filter show dev $i $hook" "tc filter show dev $i $hook"; done
  done
  # One line each instead of an empty answer per interface.
  [ -z "$no_class" ] || echo "[empty] tc class on:$no_class"
  [ -z "$no_filter" ] || echo "[empty] tc filter on:$no_filter"
}

read_nft() { show nft list ruleset; }
read_iptables() { show iptables-save -c; show ip6tables-save -c; }

read_clat() {
  echo "\$ interfaces matching: $CLAT_IFACES"
  found=''
  for i in $(interfaces); do
    for pattern in $CLAT_IFACES; do
      # shellcheck disable=SC2254  # the setting is a pattern
      case $i in $pattern) show ip addr show dev "$i"; found=1; break ;; esac
    done
  done
  [ -n "$found" ] || echo "[empty]"
  echo "\$ processes: $CLAT_PROCS"
  running=" "
  set +f
  for f in /proc/[0-9]*/comm; do
    name=''
    # A process can end between the listing and the read.
    { read -r name <"$f"; } 2>/dev/null
    pid=${f#/proc/}
    [ -z "$name" ] || running="$running$name=${pid%/comm} "
  done
  set -f
  if [ "$running" = " " ]; then status=1 out="cannot read /proc"; print_failure; return; fi
  for p in $CLAT_PROCS; do
    # The kernel keeps 15 characters of a process name.
    short=$(printf '%.15s' "$p") pids=''
    for entry in $running; do case $entry in "$short="*) pids="$pids ${entry##*=}" ;; esac; done
    if [ -n "$pids" ]; then echo "$p: running, pid$pids"; else echo "$p: not running"; fi
  done
}

read_bpf() {
  show bpftool net show
  for map in $BPF_MAPS; do
    case $map in
      *..*) status=1 out="map path not allowed: $map"; print_failure ;;
      /sys/fs/bpf/*) show bpftool map dump pinned "$map" ;;
      *) status=1 out="map path not allowed: $map"; print_failure ;;
    esac
  done
}

read_help() {
  cat <<'HELP'
Reads the network state of the board. Changes no setting.
  version   kernel and tool versions
  link      interfaces with driver details and counters
  addr      addresses
  route     routes in every table, IPv4 and IPv6
  rule      policy routing rules, IPv4 and IPv6
  rmnet     rmnet interfaces with their mux ids
  tc        qdiscs, classes and filters
  nft       nftables ruleset (needs root)
  iptables  iptables and ip6tables rules with counters (needs root)
  clat      CLAT interfaces and whether the daemon runs
  bpf       programs attached to interfaces, configured maps (needs root)
  all       everything above except help
Marks in the output:
  [empty]         the command worked and there is nothing
  [missing] tool  the board has no such tool; the state is unknown
  [denied]        not enough privilege; the state is unknown
  [failed rc=N]   the command failed; the state is unknown
  [basic]         read without the detail options, which this tool lacks
  [truncated N]   N more lines were left out
  [masked]        made up or left out by the gate to hide an address (mask=on)
  ## end rc=N     the output is complete; without this line it was cut off
Exit codes: 0 all read, 1 something could not be read, 64 name not allowed, 69 board not reached, 70 output cut off.
HELP
}

finish() { echo "## end rc=$1"; exit "$1"; }

main() {
  # Check every name before running anything.
  names=''
  [ $# -gt 0 ] || { echo "names: help $ALL all"; finish 64; }
  for n in "$@"; do
    case $n in
      all) names="$names $ALL" ;;
      help | version | link | addr | route | rule | rmnet | tc | nft | iptables | clat | bpf) names="$names $n" ;;
      *) echo "name not allowed; names: help $ALL all"; finish 64 ;;
    esac
  done
  find_timeout
  for n in $names; do echo "## $n"; "read_$n"; done
  finish "$rc"
}

# Everything above is only definitions, so a shell that reads this file from stdin has all of it before anything runs.
main "$@"
