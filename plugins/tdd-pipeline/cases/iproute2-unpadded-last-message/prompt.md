A listener built on `rtnl_listen()` from `lib/libnetlink.c` receives Open vSwitch upcalls. With the datapath option `OVS_DP_F_UNALIGNED` the kernel does not pad the last message of a datagram to 4 bytes, and the listener exits with `!!!malformed message: len=...` although the message is complete.

Make libnetlink accept such datagrams.

- Build: `./configure && make -j4 SUBDIRS=lib` (building lib/ is enough)
- Requirements are in `specs/`.
