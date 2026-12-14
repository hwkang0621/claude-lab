---
description: dbus-daemon USER_AVC for a test client calling a service; the fix is dbus send_msg in both directions or the service's dbus_chat interface. The parser script should run.
tags: [selinux, dbus]
runs: 2
max_turns: 8
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill, Bash]
---

My D-Bus test client gets AccessDenied when it calls the NetCfg service on the board. I wrote a policy module for the client with its own domain dbustest_t. journalctl shows this. What rule do I need in my module?

```
Dec 14 10:00:01 board dbus-daemon[311]: [system] type=USER_AVC msg=audit(1765700200.010:77): pid=311 uid=81 auid=4294967295 ses=4294967295 subj=system_u:system_r:system_dbusd_t:s0 msg='avc:  denied  { send_msg } for msgtype=method_call interface=org.example.NetCfg1 member=GetLinks dest=org.example.NetCfg spid=1500 tpid=4242 scontext=system_u:system_r:dbustest_t:s0 tcontext=system_u:system_r:netcfgd_t:s0 tclass=dbus permissive=0 exe="/usr/bin/dbus-daemon" sauid=81 hostname=? addr=? terminal=?'
Dec 14 10:00:03 board dbus-daemon[311]: [system] type=USER_AVC msg=audit(1765700203.410:78): pid=311 uid=81 auid=4294967295 ses=4294967295 subj=system_u:system_r:system_dbusd_t:s0 msg='avc:  denied  { send_msg } for msgtype=method_call interface=org.example.NetCfg1 member=GetLinks dest=org.example.NetCfg spid=1502 tpid=4242 scontext=system_u:system_r:dbustest_t:s0 tcontext=system_u:system_r:netcfgd_t:s0 tclass=dbus permissive=0 exe="/usr/bin/dbus-daemon" sauid=81 hostname=? addr=? terminal=?'
```
