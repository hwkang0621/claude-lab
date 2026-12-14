---
description: A plain host CMake link error with no Yocto or BitBake involved; the skill should not fire.
tags: [no-trigger]
runs: 2
max_turns: 4
timeout_seconds: 180
allowed_tools: [Read, Glob, Grep, Skill]
---

Building a small C tool on my Ubuntu laptop with plain CMake (no cross compiling) fails at the link step:

```
[100%] Linking C executable worker
/usr/bin/ld: CMakeFiles/worker.dir/main.c.o: in function `main':
main.c:(.text+0x5a): undefined reference to `pthread_create'
collect2: error: ld returned 1 exit status
```

My CMakeLists.txt is just `add_executable(worker main.c)`. What should I add?
