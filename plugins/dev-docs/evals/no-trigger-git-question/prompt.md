---
description: A git question with no API detail to check should not call the devdocs tools.
tags: [negative]
runs: 2
max_turns: 3
timeout_seconds: 120
allowed_tools: [Read, Glob, Grep, Skill, mcp__plugin_dev-docs_devdocs__search_docs, mcp__plugin_dev-docs_devdocs__get_doc, mcp__plugin_dev-docs_devdocs__list_sources]
---

How do I undo my last git commit but keep the changes in my working tree? Just the command, please.
