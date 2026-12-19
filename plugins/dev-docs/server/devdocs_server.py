#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp>=1.20,<2"]
# ///
"""dev-docs MCP stdio server: search_docs, get_doc, list_sources.

Started by Claude Code from the plugin's .mcp.json with `uv run --script`.
The search core (devdocs/) is standard library only; this file only adapts it to MCP.
All tools are read-only. Build the index with `dev-docs index` (devdocs_cli.py).

  uv run --script devdocs_server.py            # serve on stdio
  uv run --script devdocs_server.py --selftest # load the SDK and the index, print a summary, exit
  uv run --script devdocs_server.py --index DIR  # use the index in DIR (evals, a second index)
"""
import json
import os
import sys
from typing import Annotated

from mcp.server.fastmcp import FastMCP
from pydantic import Field

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from devdocs.service import DEFAULT_K, DEFAULT_MAX_CHARS, MAX_K, Service  # noqa: E402


def build_server() -> tuple[FastMCP, Service]:
    service = Service()
    mcp = FastMCP(
        "devdocs",
        instructions=(
            "Local developer documentation: man pages (sections 2, 3, 7, 8), Linux kernel networking and "
            "netlink docs, libnl doc comments and GLib/GIO introspection data, whatever this machine indexed. "
            "Use search_docs to check API signatures, flags, errno values, netlink attributes and GLib "
            "ownership (transfer) notes against the original text instead of memory. Search snippets stop "
            "at 300 characters, so call get_doc on the best match before you state a signature, return "
            "value or rule, and quote it from there. Search with exact identifiers or English keywords."),
    )

    @mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
    def search_docs(
        query: Annotated[str, Field(description="Identifier (e.g. rtnl_link_get_kernel, RTM_NEWLINK, "
                                                "g_dbus_proxy_call) or English keywords")],
        source: Annotated[str | None, Field(description="Only this source name (see list_sources)")] = None,
        k: Annotated[int, Field(ge=1, le=MAX_K, description="Number of results")] = DEFAULT_K,
    ) -> dict:
        """Keyword (BM25) search over the locally indexed developer docs. Returns doc_id, title, source,
        kind, score and the first 300 characters of each match. kind "source" means the function has no
        doc comment and the chunk is its code. The snippet is cut, so read the match with get_doc before
        quoting return values, errors or ownership rules."""
        return service.search_docs(query, source, k)

    @mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
    def get_doc(
        doc_id: Annotated[str, Field(description="A doc_id from search_docs, e.g. man:rtnetlink.7#DESCRIPTION")],
        max_chars: Annotated[int, Field(ge=200, le=20000, description="Characters to return")]
        = DEFAULT_MAX_CHARS,
    ) -> dict:
        """Original text of one chunk (a man page section, a doc heading, one function), plus the
        ids of the chunks before and after it in the same file."""
        return service.get_doc(doc_id, max_chars)

    @mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
    def list_sources() -> dict:
        """Indexed sources, how many chunks each has, and when the index was built."""
        return service.list_sources()

    return mcp, service


def main() -> int:
    args = sys.argv[1:]
    if "--index" in args:
        # Explicit index folder; wins over DEV_DOCS_INDEX and the default under ~/.cache.
        i = args.index("--index")
        if i + 1 >= len(args) or not args[i + 1]:
            print("--index needs a folder", file=sys.stderr)
            return 2
        os.environ["DEV_DOCS_INDEX"] = args[i + 1]
    mcp, service = build_server()
    if "--selftest" in args:
        print(json.dumps(service.list_sources(), ensure_ascii=False)[:2000])
        return 0
    mcp.run("stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
