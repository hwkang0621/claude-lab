#!/usr/bin/env bash
# Fetch the public documents for the dev-docs / grep comparison (SPEC-003) into DIR/docs and index them
# into DIR/index. Nothing here is committed. Ubuntu 24.04 only: man pages and .gir files come from its packages.
#   corpus.sh DIR
set -euo pipefail
here=$(cd "$(dirname "$0")/.." && pwd)
dir=${1:?usage: corpus.sh DIR}
mkdir -p "$dir/docs/man" "$dir/docs/gir" "$dir/docs/kernel" "$dir/tmp"
cd "$dir"

# libnl at the release the questions name.
git -c advice.detachedHead=false clone -q --depth 1 --branch libnl3_9_0 https://github.com/thom311/libnl docs/libnl-3.9.0
rm -rf docs/libnl-3.9.0/.git

# Kernel networking and netlink docs only.
git -c advice.detachedHead=false clone -q --depth 1 --filter=blob:none --sparse --branch v6.12 \
  https://github.com/torvalds/linux tmp/linux
git -C tmp/linux sparse-checkout set Documentation/networking Documentation/userspace-api/netlink
cp -r tmp/linux/Documentation/networking tmp/linux/Documentation/userspace-api/netlink docs/kernel/

# Packages are unpacked, not installed. Aliases (symlinks) go first: unpacking them would copy pages.
(cd tmp && apt-get download -q manpages manpages-dev gir1.2-glib-2.0-dev >/dev/null)
for deb in tmp/*.deb; do dpkg-deb -x "$deb" tmp/root; done
for s in 2 3 7 8; do [ -d "tmp/root/usr/share/man/man$s" ] && cp -r "tmp/root/usr/share/man/man$s" docs/man/; done
find docs/man -type l -delete
find docs/man -name '*.gz' -exec gunzip {} +
for g in GLib-2.0 GObject-2.0 Gio-2.0; do
  find tmp/root/usr -type f -name "$g.gir" -exec cp {} docs/gir/ \;
  [ -f "docs/gir/$g.gir" ] || { echo "missing $g.gir" >&2; exit 1; }
done
rm -rf tmp

cat > dev-docs.toml <<'TOML'
[[sources]]
name = "man"
type = "man"
paths = ["docs/man"]
sections = ["2", "3", "7", "8"]

[[sources]]
name = "kernel"
type = "rst"
paths = ["docs/kernel/networking", "docs/kernel/netlink"]

[[sources]]
name = "libnl-3.9"
type = "cdoc"
paths = ["docs/libnl-3.9.0"]
exclude = ["*/tests/*", "*/python/*"]

[[sources]]
name = "gir"
type = "gir"
paths = ["docs/gir/GLib-2.0.gir", "docs/gir/GObject-2.0.gir", "docs/gir/Gio-2.0.gir"]
TOML
DEV_DOCS_INDEX="$dir/index" python3 -I "$here/server/devdocs_cli.py" index --config dev-docs.toml
echo "files: $(find docs -type f | wc -l), size: $(du -sm docs | cut -f1) MB"
