"""What the three MCP tools do, without any MCP code (so the CLI and tests can call it)."""
from __future__ import annotations

import os

from .config import index_dir
from .store import Index, IndexMissing

MAX_K = 20
DEFAULT_K = 5
DEFAULT_MAX_CHARS = 4000
MAX_CHARS_CAP = 20000

CLI_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "devdocs_cli.py")


def index_command() -> str:
    """The command that builds the index on this machine, ready to paste (no `dev-docs` alias needed)."""
    python = "py -3" if os.name == "nt" else "python3"
    return f'{python} "{CLI_PATH}" index'


NO_INDEX_MESSAGE = ("색인이 없음, `dev-docs index`를 먼저 실행하세요. "
                    "(No index yet: run `dev-docs index` in a terminal first; see the dev-docs plugin README.)")


class Service:
    def __init__(self, directory: str | None = None) -> None:
        self.index = Index(directory or index_dir())

    def _open(self) -> dict | None:
        try:
            self.index.refresh()
        except IndexMissing:
            return {"status": "no_index", "message": NO_INDEX_MESSAGE, "index_path": self.index.path,
                    "index_command": index_command()}
        return None

    def search_docs(self, query: str, source: str | None = None, k: int = DEFAULT_K) -> dict:
        missing = self._open()
        if missing:
            return missing
        query = (query or "").strip()
        if not query:
            return {"status": "error", "message": "query is empty"}
        k = max(1, min(int(k or DEFAULT_K), MAX_K))
        if source:
            names = [s["name"] for s in self.index.sources()]
            if source not in names:
                return {"status": "error", "message": f"unknown source {source!r}", "sources": names}
        results = self.index.search(query, k, source or None)
        out = {"status": "ok", "query": query, "results": results}
        if not results:
            out["message"] = ("No match. Try the exact identifier (function, macro, struct or constant name) "
                              "or English keywords; stage 1 is keyword search only.")
        return out

    def get_doc(self, doc_id: str, max_chars: int = DEFAULT_MAX_CHARS) -> dict:
        missing = self._open()
        if missing:
            return missing
        doc = self.index.get((doc_id or "").strip())
        if doc is None:
            return {"status": "not_found", "doc_id": doc_id,
                    "similar": self.index.similar_ids(doc_id or ""),
                    "message": "No such doc_id; use an id returned by search_docs."}
        max_chars = max(200, min(int(max_chars or DEFAULT_MAX_CHARS), MAX_CHARS_CAP))
        text = doc["text"]
        return {"status": "ok", "doc_id": doc["doc_id"], "title": doc["title"], "source": doc["source"],
                "kind": doc["kind"], "text": text[:max_chars], "truncated": len(text) > max_chars, "total_chars": len(text),
                "prev": doc["prev"], "next": doc["next"]}

    def list_sources(self) -> dict:
        missing = self._open()
        if missing:
            return missing
        return {"status": "ok", "index_path": self.index.path,
                "created_at": self.index.meta.get("created_at"),
                "n_docs": self.index.meta.get("n_docs"), "sources": self.index.sources()}
