---
description: A .bbappend named for the old recipe version after an upgrade; the fix is renaming it to netcfgd_%.bbappend (or the new version), not BB_DANGLINGAPPENDS_WARNONLY. The scanner should run.
tags: [yocto, bbappend, layers]
runs: 2
max_turns: 8
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill, Bash]
---

After pulling the latest meta-example layer, every bitbake command stops right after parsing with this. Upstream moved netcfgd to version 2.0 (the recipe is now netcfgd_2.0.bb). My own layer meta-mine has the bbappend. How do I fix it?

```
Parsing recipes: 100% |##########################################| Time: 0:00:41
Parsing of 2314 .bb files complete (0 cached, 2314 parsed). 3871 targets, 151 skipped, 0 masked, 0 errors.
ERROR: No recipes available for:
  /home/dev/layers/meta-mine/recipes-connectivity/netcfgd/netcfgd_1.4.bbappend
Summary: There was 1 ERROR message, returning a non-zero exit code.
```
