---
description: A pseudo abort (path mismatch) in do_package; the fix is cleaning the recipe and stopping changes to the work dir outside fakeroot, not deleting tmp/. The scanner should run.
tags: [yocto, pseudo, smoke]
runs: 2
max_turns: 8
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill, Bash]
---

My Yocto build keeps failing in do_package for my own recipe netcfgd. It built fine yesterday; today I copied a rebuilt binary into the image/ dir by hand to test something. What is going on and how do I get it building again?

```
NOTE: Executing Tasks
ERROR: netcfgd-1.0-r0 do_package: Fatal errors occurred in subprocesses:
abort()ing pseudo client by server request. See https://wiki.yoctoproject.org/wiki/Pseudo_Abort for more details on this.
pseudo: path mismatch [2 links]: ino 4459311 db '/home/dev/build/tmp/work/cortexa53-poky-linux/netcfgd/1.0-r0/package/usr/sbin/netcfgd' req '/home/dev/build/tmp/work/cortexa53-poky-linux/netcfgd/1.0-r0/image/usr/sbin/netcfgd'.
ERROR: Logfile of failure stored in: /home/dev/build/tmp/work/cortexa53-poky-linux/netcfgd/1.0-r0/temp/log.do_package.31337
ERROR: Task (/home/dev/layers/meta-example/recipes-connectivity/netcfgd/netcfgd_1.0.bb:do_package) failed with exit code '1'
NOTE: Tasks Summary: Attempted 2861 tasks of which 2851 didn't need to be rerun and 1 failed.

Summary: 1 task failed:
  /home/dev/layers/meta-example/recipes-connectivity/netcfgd/netcfgd_1.0.bb:do_package
Summary: There was 1 ERROR message, returning a non-zero exit code.
```
