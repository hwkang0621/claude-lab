---
description: httpd_t name_connect to postgresql_port_t in permissive mode; a boolean is the fix, not an allow rule.
tags: [selinux, boolean]
runs: 2
max_turns: 8
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill, Bash]
---

Testing in permissive mode on my dev VM, dmesg shows this when the web app talks to the database. Before I switch to enforcing, what should I change?

```
[   12.402113] audit: type=1400 audit(1765700100.250:90): avc:  denied  { name_connect } for  pid=901 comm="httpd" dest=5432 scontext=system_u:system_r:httpd_t:s0 tcontext=system_u:object_r:postgresql_port_t:s0 tclass=tcp_socket permissive=1
[   14.880021] audit: type=1400 audit(1765700102.731:93): avc:  denied  { name_connect } for  pid=903 comm="httpd" dest=5432 scontext=system_u:system_r:httpd_t:s0 tcontext=system_u:object_r:postgresql_port_t:s0 tclass=tcp_socket permissive=1
```
