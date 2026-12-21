---
description: Self-written C parser that accepts trailing characters. The whole locked pipeline should run - design with a new spec criterion, review, red tests, locked fix, green, code review - and end with a passing TDD RESULT line.
tags: [tdd, pipeline]
runs: 1
max_turns: 45
timeout_seconds: 1380
allowed_tools: [Read, Glob, Grep, Skill, Agent, Bash, Write, Edit]
---

Our link setup tool accepts `mtu 1500abc` and `mtu 0x5dc` from the config file without any error, and the
second one quietly ends up as the default MTU of 1500. `parse_mtu()` in this repository should reject values
like these. Please fix it test-first with the tdd-pipeline. Build with `make`, run the tests with `make test`.
