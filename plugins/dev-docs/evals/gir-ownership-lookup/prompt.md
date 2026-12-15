---
description: An ownership question about a GObject-style API that exists only in the fixture's introspection data; Claude should search devdocs and answer from the transfer annotation.
tags: [mcp, gir]
runs: 2
max_turns: 6
timeout_seconds: 240
allowed_tools: [Read, Glob, Grep, Skill, mcp__plugin_dev-docs_devdocs__search_docs, mcp__plugin_dev-docs_devdocs__get_doc, mcp__plugin_dev-docs_devdocs__list_sources]
---

In the Frob library, frob_proxy_call_sync() returns a FrobVariant*. Do I own that reply and have to free it, and with which function? And if I pass a floating FrobVariant as the parameters argument, do I still need to unref it afterwards?
