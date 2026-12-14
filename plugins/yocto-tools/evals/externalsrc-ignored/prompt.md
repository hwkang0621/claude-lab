---
description: EXTERNALSRC written with the pre-honister override syntax on scarthgap, so it is silently ignored; the fix is EXTERNALSRC:pn-netcfgd. The scanner should run.
tags: [yocto, externalsrc, override-syntax]
runs: 2
max_turns: 8
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill, Bash]
---

I'm on Yocto scarthgap and want netcfgd to build from my local checkout in /home/dev/src/netcfgd instead of git. I put this in conf/local.conf, but bitbake still fetches from git and my local changes never show up:

```
INHERIT += "externalsrc"
EXTERNALSRC_pn-netcfgd = "/home/dev/src/netcfgd"
```

`bitbake netcfgd` prints:

```
NOTE: Running task 1203 of 2861 (/home/dev/layers/meta-example/recipes-connectivity/netcfgd/netcfgd_1.0.bb:do_fetch)
NOTE: recipe netcfgd-1.0-r0: task do_fetch: Started
NOTE: recipe netcfgd-1.0-r0: task do_fetch: Succeeded
NOTE: Running task 1210 of 2861 (/home/dev/layers/meta-example/recipes-connectivity/netcfgd/netcfgd_1.0.bb:do_unpack)
```

Why is EXTERNALSRC ignored?
