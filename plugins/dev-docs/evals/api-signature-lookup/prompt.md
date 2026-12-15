---
description: An API question about a function only the local docs know (the fixture's made-up nlx library); Claude should search the devdocs index and quote the signature and the error code from it.
tags: [mcp, smoke]
runs: 2
max_turns: 6
timeout_seconds: 240
allowed_tools: [Read, Glob, Grep, Skill, mcp__plugin_dev-docs_devdocs__search_docs, mcp__plugin_dev-docs_devdocs__get_doc, mcp__plugin_dev-docs_devdocs__list_sources]
---

I'm calling nlx_link_set_mtu from the nlx netlink helper library in my daemon. What is its exact C signature, and what does it return if the link is still up when I call it?
