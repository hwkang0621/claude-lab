Reading a bond interface from the kernel with libnl gives wrong settings. `ip -d link show bond0` shows miimon 100, min_links 2 and xmit_hash_policy layer3+4, but after reading the same link into a libnl link cache, `rtnl_link_bond_get_miimon()` and `rtnl_link_bond_get_min_links()` return 0 and `rtnl_link_bond_get_hashing_type()` returns the wrong value.

Fix libnl so that every bond setting read from netlink ends up with its own value.

- Build: `./autogen.sh && ./configure --disable-cli --disable-static && make -j4`
- Requirements are in `specs/`.
