---
description: A plain Unix permission problem with no AVC lines; the SELinux skill should not load.
tags: [selinux, no-trigger]
runs: 2
max_turns: 4
timeout_seconds: 180
allowed_tools: [Read, Glob, Grep, Skill]
---

My daemon runs as user netcfg and gets EACCES opening /var/lib/netcfg/state.db. `ls -l` shows `-rw------- 1 root root 8192 /var/lib/netcfg/state.db`. How do I fix it?
