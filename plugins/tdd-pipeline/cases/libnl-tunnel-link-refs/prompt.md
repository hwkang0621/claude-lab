A monitoring daemon prints the details of a vxlan interface every few seconds with `nl_object_dump()` and `NL_DUMP_DETAILS`. The vxlan interface runs over `eth0`. After `eth0` is removed from the link cache its object is never freed, and a debugger shows its reference count growing by one with every print.

Fix the leak in libnl.

- Build: `./autogen.sh && ./configure --disable-cli --disable-static && make -j4`
- Requirements are in `specs/`.
