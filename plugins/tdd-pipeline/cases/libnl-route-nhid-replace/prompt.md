A routing daemon keeps an IPv6 route cache with libnl and feeds it the kernel's notifications. The route `2001:db8:1::/64` uses next hop group 20 (`fe80::1` on eth1, `fe80::2` on eth2). After `ip -6 route replace 2001:db8:1::/64 nhid 12`, where 12 is `fe80::3` on eth3, `ip -6 route` shows one next hop, but the cached route has three: `fe80::1`, `fe80::2` and `fe80::3`.

Fix libnl so that the cache follows the kernel.

- Build: `./autogen.sh && ./configure --disable-cli --disable-static && make -j4`
- Requirements are in `specs/`.
