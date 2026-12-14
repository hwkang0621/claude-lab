---
description: A request with nothing to do with netlink, GVariant or child processes should not load a review skill.
tags: [negative]
runs: 2
max_turns: 3
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill]
---

What's a short shell one-liner that counts the lines in every .c file under the current directory, with a total at the end? Just the command, please.
