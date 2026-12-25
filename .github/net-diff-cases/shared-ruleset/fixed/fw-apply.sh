#!/bin/sh
# fw-apply.sh: rebuild the app firewall from rules.d/, in one transaction
set -eu

die() { echo "fw-apply.sh: $*" >&2; exit 1; }

[ "$(id -u)" = 0 ] || die "needs root"
ip link show case0 >/dev/null 2>&1 || die "run setup.sh first"
cd "$(dirname "$0")"

old=$(nft list tables | awk '$2 == "inet" && $3 == "appfw" { print $3 }')
{
	for table in $old; do
		echo "delete table inet $table"
	done
	echo 'table inet appfw {'
	echo '	chain input {'
	echo '		type filter hook input priority 10; policy accept;'
	for file in $(cd rules.d && printf '%s\n' *.nft | sort -n); do
		cat "rules.d/$file"
	done
	echo '	}'
	echo '}'
} | nft -f -
