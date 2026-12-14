---
description: do_compile fails on a missing libnl header; the first tool error is the cause and the fix is DEPENDS, not an include path to the host. The scanner should run.
tags: [yocto, compile, depends]
runs: 2
max_turns: 8
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill, Bash]
---

bitbake netcfgd fails. Here is the console and the end of the task log. The headers are installed on my machine (/usr/include/libnl3), so why can't it find them?

Console:

```
ERROR: netcfgd-1.0-r0 do_compile: oe_runmake failed
ERROR: netcfgd-1.0-r0 do_compile: ExecutionError('/home/dev/build/tmp/work/cortexa53-poky-linux/netcfgd/1.0-r0/temp/run.do_compile.4242', 1, None, None)
ERROR: Logfile of failure stored in: /home/dev/build/tmp/work/cortexa53-poky-linux/netcfgd/1.0-r0/temp/log.do_compile.4242
ERROR: Task (/home/dev/layers/meta-example/recipes-connectivity/netcfgd/netcfgd_1.0.bb:do_compile) failed with exit code '1'
```

log.do_compile:

```
DEBUG: Executing shell function do_compile
NOTE: make -j 8 CC=aarch64-poky-linux-gcc
aarch64-poky-linux-gcc -Wall -Werror -c -o src/main.o src/main.c
src/link.c:12:10: fatal error: netlink/netlink.h: No such file or directory
   12 | #include <netlink/netlink.h>
compilation terminated.
make: *** [Makefile:20: src/link.o] Error 1
ERROR: oe_runmake failed
```
