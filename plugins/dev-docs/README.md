# dev-docs

Search the developer docs on your own machine (man pages, kernel networking docs, libnl, GLib/GIO) from
Claude Code. A small MCP server (`devdocs`) keeps a BM25 keyword index and returns the original text, so
signatures, flags and ownership rules come from the docs instead of from memory. This is stage 1 of
SPEC-001: keyword search only; embeddings and hybrid search come later.

- MCP tools (read-only): `search_docs(query, source?, k?)`, `get_doc(doc_id, max_chars?)`, `list_sources()`
- `dev-docs-lookup` skill: tells Claude when to look something up and to cite the `doc_id`

Nothing leaves the machine: the server reads local files, has no network code, and keeps its index under
`~/.cache/claude-lab/dev-docs/`. Config: `~/.config/claude-lab/dev-docs.toml`.

## Install (no admin rights needed)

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

## Windows

Works natively on Windows (no WSL). Differences from the steps above:

- Install uv with `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`, then open
  a new terminal and a new Claude Code window so both see the new PATH. Until then `/mcp` shows `devdocs` as failed.
- There is no `dev-docs` alias; run the CLI by path. The tools' `no_index` answer gives the exact `index_command`.
  ```
  $DD = "$env:USERPROFILE\.claude\plugins\cache\hwkang-claude-lab\dev-docs\<version>\server\devdocs_cli.py"
  py -3 $DD init-config
  py -3 $DD index
  ```
- Windows has no man pages or `/usr/share/gir-1.0`, so remove the `man` source from the config and index source
  checkouts instead (libnl, a kernel tree's `Documentation/`).
- Doc ids always use `/`, also on Windows. An index built before 0.1.2 on Windows has `\` in its ids: run
  `index` again.

## Sources

`dev-docs.toml` has one `[[sources]]` table per set of docs; `type` is `man`, `rst` (kernel `Documentation/`),
`cdoc` (`/** */` comments in C sources and headers, e.g. a libnl checkout) or `gir` (GObject
introspection XML, e.g. `/usr/share/gir-1.0/Gio-2.0.gir`). Paths may use `~` and are relative to the config
file. `DEV_DOCS_INDEX=<dir>` moves the index (tests and CI use it).

A `cdoc` source also indexes functions that have no `/** */` comment, from their definition in a `.c` file:
the signature and the first 60 lines of the body. These hits have `kind: "source"` (comment hits have
`kind: "doc"`), rank a little lower, and are skipped when the same name is documented anywhere in the source,
for example in its header. Static functions are left out. Add `undocumented = false` to a source to index
comments only. In libnl 3.9.0 this adds about 1,250 functions such as `rtnl_route_add`.

Long man page sections and kernel doc headings (over 3,000 characters, e.g. DESCRIPTION in `prctl(2)`) are
indexed in parts: `man:prctl.2#DESCRIPTION`, `#DESCRIPTION~2`, `#DESCRIPTION~3`, ... A part keeps an option
together with its description where it fits, and `next` / `prev` lead to the neighbouring part.

The index format changed in 0.1.3 and 0.1.4: after updating the plugin, run `index` again. Until then the
tools answer `no_index` with the command to run.

### libnl at the version you use

Index the libnl source at the release your product builds, not web Doxygen pages: those are generated
from the same `/** */` comments but often lag behind or mix versions, and a stale page can give a wrong
answer. The `cdoc` source reads the comments straight from `.c` and `.h` files.

1. Find the version. In a Yocto build the recipe file name has it (`libnl_3.9.0.bb`), or run
   `bitbake -e libnl | grep '^PV='`.
2. Fetch that tag into a folder named after the version (tags look like `libnl3_9_0`):
   ```
   git clone --depth 1 --branch libnl3_9_0 https://github.com/thom311/libnl ~/docs/libnl-3.9.0
   ```
3. Add it to `~/.config/claude-lab/dev-docs.toml`, with the version in the source name:
   ```
   [[sources]]
   name = "libnl-3.9"
   type = "cdoc"
   paths = ["~/docs/libnl-3.9.0"]
   exclude = ["*/tests/*", "*/python/*"]
   ```
4. Run `dev-docs index` again.

Each hit shows its version twice: in the source name and in the folder at the start of the path, e.g.
`libnl-3.9:libnl-3.9.0/lib/route/link.c#rtnl_link_get_kernel`. For a second version, add another
`[[sources]]` table and folder (`libnl-3.7`, `~/docs/libnl-3.7.0`). Both versions then answer the same
query and share the top results, so index only the versions you need and narrow with
`search_docs(source="libnl-3.7")` or `dev-docs search ... --source libnl-3.7`. If you rename the folder,
re-index, because doc ids include it.

## Tests
- Unit tests (standard library only): `python3 -I tests/test_devdocs_core.py`
- Server test over stdio (needs uv): `python3 -I tests/test_devdocs_server.py`. CI runs both in `validate.yml`.
- Retrieval quality: `dev-docs eval evals/retrieval/queries.jsonl` against your real index (recall@5, MRR@10
  by query kind; ids in the file assume Debian/Ubuntu paths), or
  `evals/retrieval/fixture-queries.jsonl` against the test fixtures.
- Compared with grep: `compare/questions.json` has 12 questions with answers from public documents,
  `compare/corpus.sh DIR` fetches and indexes those documents, and
  `python3 -I .github/scripts/docs_compare.py check DIR` (repository root) checks both without Claude. Real runs
  start by hand from the `dev-docs-compare` workflow (SPEC-003).
- Claude evals: `evals/` cases start the real server on the fixture index. `claude plugin eval` gives each
  run its own HOME and doesn't pass your environment to the server, so evaluate a copy whose `.mcp.json`
  points at the index (CI does the same):
  `cp -r . /tmp/dd && RUNNER_TEMP=/tmp EVAL_PATCH_MCP=1 /tmp/dd/evals/setup.sh && claude plugin eval /tmp/dd --ablation none --runs 1 --allow-real-servers --allow-tools 'mcp__plugin_dev-docs_devdocs__*'`.
