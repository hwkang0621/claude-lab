#!/usr/bin/env python3
"""dev-docs command line (Python 3.11+ standard library only).

  dev-docs index [--config FILE]        build the index from the config's sources
  dev-docs search QUERY [--source S] [-k N]
  dev-docs get DOC_ID [--max-chars N]
  dev-docs sources                       what is indexed
  dev-docs eval QUERIES.jsonl [--json]   recall@5 / MRR@10
  dev-docs init-config [--force]         write an example config

Config: ${XDG_CONFIG_HOME:-~/.config}/claude-lab/dev-docs.toml
Index:  ${XDG_CACHE_HOME:-~/.cache}/claude-lab/dev-docs/ (or $DEV_DOCS_INDEX)
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from devdocs import config, store  # noqa: E402
from devdocs.evaluate import evaluate, load_queries  # noqa: E402
from devdocs.service import Service  # noqa: E402


def _print(obj: dict) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def cmd_index(args: argparse.Namespace) -> int:
    try:
        sources, origin = config.load_sources(args.config)
    except config.ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2
    print(f"sources from {origin}", file=sys.stderr)
    result = store.build(sources, config.index_dir())
    print(f"indexed {result['n_docs']} chunks into {result['index']}", file=sys.stderr)
    if result["n_docs"] == 0:
        print("warning: nothing was indexed; check the paths in the config", file=sys.stderr)
        return 1
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    res = Service().search_docs(args.query, args.source, args.k)
    if args.json or res.get("status") != "ok":
        _print(res)
    else:
        for i, r in enumerate(res["results"], 1):
            mark = "  [source, no doc comment]" if r.get("kind") == "source" else ""
            print(f"{i:2}. {r['score']:7.3f}  {r['doc_id']}{mark}\n    {r['title']}\n    {r['snippet'][:160]}")
        if not res["results"]:
            print(res.get("message", "no results"))
    return 0 if res.get("status") == "ok" else 1


def cmd_get(args: argparse.Namespace) -> int:
    res = Service().get_doc(args.doc_id, args.max_chars)
    if args.json or res.get("status") != "ok":
        _print(res)
    else:
        print(f"{res['doc_id']}  ({res['title']})\nprev: {res['prev']}\nnext: {res['next']}\n")
        print(res["text"])
        if res["truncated"]:
            print(f"\n[... {res['total_chars']} chars in total]")
    return 0 if res.get("status") == "ok" else 1


def cmd_sources(args: argparse.Namespace) -> int:
    res = Service().list_sources()
    _print(res)
    return 0 if res.get("status") == "ok" else 1


def cmd_eval(args: argparse.Namespace) -> int:
    try:
        report = evaluate(Service(), load_queries(args.queries))
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        return 1
    if args.json:
        _print(report)
        return 0
    for key, s in report["summary"].items():
        print(f"{key:16} n={s['n']:3}  recall@5={s['recall@5']}  mrr@10={s['mrr@10']}")
    misses = [q for q in report["queries"] if not q["rank"] or q["rank"] > 5]
    if misses:
        print("\nnot in top 5:")
        for q in misses:
            print(f"- {q['id']}: rank={q['rank']} top={q['top']}")
    if report["relevant_missing_from_index"]:
        print("\nexpected doc ids that are not in the index (fix the query file or the config):")
        for d in report["relevant_missing_from_index"]:
            print(f"- {d}")
    return 0


def cmd_init_config(args: argparse.Namespace) -> int:
    path = config.config_path()
    if os.path.exists(path) and not args.force:
        print(f"{path} exists; use --force to overwrite", file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(config.DEFAULT_SOURCES_TOML)
    print(f"wrote {path}; edit the paths, then run: dev-docs index")
    return 0


def _utf8_stdio() -> None:
    """Read and print UTF-8 everywhere. On Windows, Python defaults to the console's legacy code page
    (cp949, cp1252), which can't print emoji or many non-ASCII titles and paths."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass


def main(argv: list[str] | None = None) -> int:
    _utf8_stdio()
    p = argparse.ArgumentParser(prog="dev-docs", description="Local developer docs search (BM25).")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("index", help="build the index")
    s.add_argument("--config", help="config file (default: XDG config path)")
    s.set_defaults(func=cmd_index)
    s = sub.add_parser("search", help="search the index")
    s.add_argument("query")
    s.add_argument("--source")
    s.add_argument("-k", type=int, default=5)
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_search)
    s = sub.add_parser("get", help="print one chunk")
    s.add_argument("doc_id")
    s.add_argument("--max-chars", type=int, default=4000)
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_get)
    s = sub.add_parser("sources", help="list indexed sources")
    s.set_defaults(func=cmd_sources)
    s = sub.add_parser("eval", help="recall@5 and MRR@10 for a queries.jsonl file")
    s.add_argument("queries")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_eval)
    s = sub.add_parser("init-config", help="write an example config")
    s.add_argument("--force", action="store_true")
    s.set_defaults(func=cmd_init_config)
    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
