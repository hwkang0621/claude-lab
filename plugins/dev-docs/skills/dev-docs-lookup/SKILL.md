---
name: dev-docs-lookup
description: Check C/Linux API facts against the local developer docs index instead of memory. Use when a question or a code review depends on an exact function signature, flag, constant, errno value, netlink message or attribute, struct field, or GLib/GIO ownership rule (transfer full/none, floating references) for libnl, netlink/rtnetlink, Linux system calls and libc (man pages), kernel networking docs, or GLib/GIO/GDBus/GVariant, and the devdocs MCP tools (search_docs, get_doc, list_sources) are available.
allowed-tools:
  - mcp__plugin_dev-docs_devdocs__search_docs
  - mcp__plugin_dev-docs_devdocs__get_doc
  - mcp__plugin_dev-docs_devdocs__list_sources
  - Read
  - Grep
  - Glob
---

# Look it up in the local docs

The devdocs MCP server searches documents indexed on this machine: man pages (sections 2, 3, 7, 8),
kernel `Documentation/networking` and netlink docs, libnl doc comments (and the code of libnl functions
that have none), GLib/GIO introspection data, whatever the user configured. It returns original text, not summaries. Use it so that signatures, flag
names, return values and ownership rules come from the source, not from memory.

## How

1. `search_docs` with the **exact identifier** when there is one: `rtnl_link_get_kernel`, `RTM_NEWLINK`,
   `NLM_F_ACK`, `g_dbus_proxy_call`, `waitpid`. Stage 1 is keyword (BM25) search, so identifiers and
   English keywords work best. A Korean question matches only the identifiers in it: put the identifier
   or English words in `query`.
2. Narrow with `source` when the name is ambiguous (`list_sources` shows the names, e.g. `man`, `kernel`,
   `libnl`, `gir`). Raise `k` (max 20) when the first five miss.
3. `get_doc` on the best hit to read the original text. Long sections are cut at `max_chars` (default 4000):
   ask for more, or follow `next` / `prev` to the neighbouring chunk (the next man page section, heading
   or function). A long section comes in parts, `#DESCRIPTION`, `#DESCRIPTION~2`, ...: search with the option
   or setting name to land on the right part.
4. Answer from what you read. Quote the signature or the sentence that settles the question and name the
   `doc_id` it came from. If the docs and your memory disagree, say so and go with the docs.
5. A hit with `kind: "source"` is a function that has no doc comment: the chunk is its signature and the
   start of its body, not documentation. Read it with `get_doc`, and say that the answer comes from the
   source code (for example "no doc comment; from the code in lib/route/route.c"). Draw return values and
   ownership from what the code does (who allocates, who frees, `_put` or `steal` calls), and say what you
   inferred. If the body is cut (`... more lines`), say the rest was not read.

## When the tool cannot help

- `status: no_index`: tell the user the index has not been built on this machine and give them the
  `index_command` from the answer to run in a terminal (`dev-docs index` works only where they made that
  alias; see the plugin README). Then answer from what you know and say it is unchecked.
- No good hit after two or three queries: say the local docs do not cover it, then answer and mark what
  is unchecked. Do not keep searching with the same words.
- Do not use these tools for questions that do not depend on an API detail (shell one-liners, git, general
  design talk).
