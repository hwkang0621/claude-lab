# dev-docs

Search the developer docs on your own machine (man pages, kernel networking docs, libnl, GLib/GIO) from
Claude Code. A small MCP server (`devdocs`) keeps a BM25 keyword index and returns the original text, so
signatures, flags and ownership rules come from the docs instead of from memory. This is stage 1 of
SPEC-001: keyword search only; embeddings and hybrid search come later.

- MCP tools (read-only): `search_docs(query, source?, k?)`, `get_doc(doc_id, max_chars?)`, `list_sources()`
- `dev-docs-lookup` skill: tells Claude when to look something up and to cite the `doc_id`

Nothing leaves the machine: the server reads local files, has no network code, and keeps its index under
`~/.cache/claude-lab/dev-docs/`. Config: `~/.config/claude-lab/dev-docs.toml`.

## Install (home PC or a shared server, no admin rights)

1. uv, in your home directory (skip if `uv --version` works):
   ```
   curl -LsSf https://astral.sh/uv/install.sh | sh     # installs to ~/.local/bin
   ```
2. A short name for the indexer (`$PLUGIN` = this folder, e.g. your claude-lab checkout's `plugins/dev-docs`):
   ```
   alias dev-docs="python3 $PLUGIN/server/devdocs_cli.py"   # put it in ~/.bashrc
   ```
3. Choose what to index, then build the index (man pages need no config: sections 2, 3, 7, 8 of `/usr/share/man`):
   ```
   dev-docs init-config     # writes ~/.config/claude-lab/dev-docs.toml with commented examples
   dev-docs index           # re-run after changing the config or updating docs
   dev-docs search rtnl_link_get_kernel
   ```
4. Fetch the MCP SDK once so the first Claude Code start is quick (on a server without internet, run this
   while a proxy or mirror is available; uv then works from its cache in `~/.cache/uv`):
   ```
   uv run --script $PLUGIN/server/devdocs_server.py --selftest
   ```
5. Register it, either as the plugin (server + skill)
   ```
   /plugin install dev-docs --marketplace hwkang0621/claude-lab
   ```
   or as a bare MCP server for your user only:
   ```
   claude mcp add --scope user devdocs -- uv run --script $PLUGIN/server/devdocs_server.py
   ```
   Then check `/mcp` in Claude Code shows `devdocs` connected. Without an index the tools answer
   "run `dev-docs index` first" instead of failing.

## Sources

`dev-docs.toml` has one `[[source]]` per set of docs; `type` is `man`, `rst` (kernel `Documentation/`),
`cdoc` (`/** */` comments in C sources and headers, e.g. a libnl checkout) or `gir` (GObject
introspection XML, e.g. `/usr/share/gir-1.0/Gio-2.0.gir`). Paths may use `~` and are relative to the config
file. `DEV_DOCS_INDEX=<dir>` moves the index (tests and CI use it).

## Tests
- Unit tests (standard library only): `python3 -I tests/test_devdocs_core.py`
- Server test over stdio (needs uv): `python3 -I tests/test_devdocs_server.py`. CI runs both in `validate.yml`.
- Retrieval quality: `dev-docs eval evals/retrieval/queries.jsonl` against your real index (recall@5, MRR@10
  by query kind; ids in the file assume Debian/Ubuntu paths), or
  `evals/retrieval/fixture-queries.jsonl` against the test fixtures.
- Claude evals: `evals/` cases start the real server on the fixture index. Run `evals/setup.sh` first, then
  `claude plugin eval . --ablation none --runs 1 --allow-real-servers --allow-tools 'mcp__plugin_dev-docs_devdocs__*'`.
