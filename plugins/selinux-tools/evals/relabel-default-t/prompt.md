---
description: A daemon reading a config file labeled default_t; the fix is a file context and restorecon, not an allow rule. The parser script should run.
tags: [selinux, relabel, smoke]
runs: 2
max_turns: 8
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill, Bash]
---

netcfgd fails to start after I moved its config under /opt/netcfg. audit.log has this. What's wrong and how do I fix it properly?

```
type=AVC msg=audit(1765700000.101:812): avc:  denied  { read } for  pid=4242 comm="netcfgd" name="netcfgd.conf" dev="mmcblk0p2" ino=1312 scontext=system_u:system_r:netcfgd_t:s0 tcontext=system_u:object_r:default_t:s0 tclass=file permissive=0
type=SYSCALL msg=audit(1765700000.101:812): arch=c00000b7 syscall=56 success=no exit=-13 items=1 ppid=1 pid=4242 auid=4294967295 uid=0 gid=0 comm="netcfgd" exe="/usr/sbin/netcfgd" subj=system_u:system_r:netcfgd_t:s0 key=(null)
type=PATH msg=audit(1765700000.101:812): item=0 name="/opt/netcfg/etc/netcfgd.conf" inode=1312 dev=b3:02 mode=0100644 ouid=0 ogid=0 rdev=00:00 obj=system_u:object_r:default_t:s0 nametype=NORMAL
type=AVC msg=audit(1765700005.330:815): avc:  denied  { read } for  pid=4250 comm="netcfgd" name="netcfgd.conf" dev="mmcblk0p2" ino=1312 scontext=system_u:system_r:netcfgd_t:s0 tcontext=system_u:object_r:default_t:s0 tclass=file permissive=0
type=AVC msg=audit(1765700005.331:816): avc:  denied  { open } for  pid=4250 comm="netcfgd" path="/opt/netcfg/etc/netcfgd.conf" dev="mmcblk0p2" ino=1312 scontext=system_u:system_r:netcfgd_t:s0 tcontext=system_u:object_r:default_t:s0 tclass=file permissive=0
```
