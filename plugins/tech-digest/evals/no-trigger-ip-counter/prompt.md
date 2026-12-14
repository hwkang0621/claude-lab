---
description: A how-to question about an iproute2 counter. It mentions iproute2 but asks for no digest, so tech-digest should not fire.
tags: [no-trigger]
runs: 2
max_turns: 4
timeout_seconds: 180
allowed_tools: [Read, Glob, Grep, Skill]
---

In `ip -s link show eth0`, what does the RX "dropped" counter count, and how is it different from "missed"? Short answer please.
