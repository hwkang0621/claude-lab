"""Build the index into SQLite and read it back.

Layout (one file, <index dir>/index.sqlite):
- meta(key, value): format, created_at, avgdl, n_docs, k1, b
- sources(name, type, docs, paths)
- docs(num, doc_id, source, title, path, text, length, prev, next, kind): kind is doc or source
- terms(term, postings): postings = packed array('I') of (doc num, tf) pairs

The build writes to a temporary file and renames it, so a running server never
sees a half-written index. Readers reopen when the file changes.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import time
from array import array
from typing import Callable

from . import INDEX_FORMAT, bm25
from .config import Source
from .sources import Chunk, read_source

INDEX_FILE = "index.sqlite"
RERANK_DEPTH = 50  # BM25 candidates looked at for the exact-name boost
EXACT_NAME_BOOST = 1.5  # a chunk named exactly like a query word (function, macro, man page)
SOURCE_WEIGHT = 0.8  # source chunks (code of a function with no doc comment) rank a little lower


class IndexMissing(Exception):
    pass


def index_file(index_dir: str) -> str:
    return os.path.join(index_dir, INDEX_FILE)


def build(sources: list[Source], index_dir: str,
          log: Callable[[str], None] = lambda s: print(s, file=sys.stderr)) -> dict:
    os.makedirs(index_dir, exist_ok=True)
    final = index_file(index_dir)
    tmp = final + f".tmp{os.getpid()}"
    if os.path.exists(tmp):
        os.remove(tmp)
    db = sqlite3.connect(tmp)
    try:
        db.executescript("""
            CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE sources(name TEXT PRIMARY KEY, type TEXT, docs INTEGER, paths TEXT);
            CREATE TABLE docs(num INTEGER PRIMARY KEY, doc_id TEXT UNIQUE, source TEXT, title TEXT,
                              path TEXT, text TEXT, length INTEGER, prev TEXT, next TEXT, kind TEXT);
            CREATE TABLE terms(term TEXT PRIMARY KEY, postings BLOB);
        """)
        builder = bm25.Builder()
        seen_ids: set[str] = set()
        summary = {}
        for src in sources:
            missing = [p for p in src.paths if not os.path.exists(p)]
            for p in missing:
                log(f"[{src.name}] path not found, skipped: {p}")
            count = 0
            prev_chunk: Chunk | None = None
            prev_num = -1
            for chunk in read_source(src):
                if chunk.doc_id in seen_ids:
                    continue
                seen_ids.add(chunk.doc_id)
                terms = bm25.doc_terms(chunk.title, chunk.text)
                num = builder.add(terms)
                same_file = prev_chunk is not None and prev_chunk.path == chunk.path
                db.execute("INSERT INTO docs VALUES (?,?,?,?,?,?,?,?,?,?)",
                           (num, chunk.doc_id, chunk.source, chunk.title, chunk.path, chunk.text,
                            len(terms), prev_chunk.doc_id if same_file else None, None, chunk.kind))
                if same_file:
                    db.execute("UPDATE docs SET next=? WHERE num=?", (chunk.doc_id, prev_num))
                prev_chunk, prev_num = chunk, num
                count += 1
                if count % 5000 == 0:
                    log(f"[{src.name}] {count} chunks...")
            db.execute("INSERT INTO sources VALUES (?,?,?,?)",
                       (src.name, src.type, count, json.dumps(src.paths)))
            summary[src.name] = count
            log(f"[{src.name}] {count} chunks")
        db.executemany("INSERT INTO terms VALUES (?,?)",
                       ((t, arr.tobytes()) for t, arr in builder.postings.items()))
        meta = {"format": INDEX_FORMAT, "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                "avgdl": builder.avgdl, "n_docs": len(builder.lengths), "k1": bm25.K1, "b": bm25.B}
        db.executemany("INSERT INTO meta VALUES (?,?)", ((k, json.dumps(v)) for k, v in meta.items()))
        db.commit()
    except BaseException:
        db.close()
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    db.close()
    os.replace(tmp, final)
    return {"index": final, "sources": summary, "n_docs": meta["n_docs"]}


class Index:
    """Read side. Cheap to keep open; call refresh() before each request."""

    def __init__(self, index_dir: str) -> None:
        self.path = index_file(index_dir)
        self.db: sqlite3.Connection | None = None
        self.mtime = 0.0
        self.lengths = array("I")
        self.doc_source: list[str] = []
        self.meta: dict = {}

    def refresh(self) -> None:
        try:
            mtime = os.stat(self.path).st_mtime
        except FileNotFoundError:
            self.close()
            raise IndexMissing(self.path)
        if self.db is not None and mtime == self.mtime:
            return
        self.close()
        db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True, check_same_thread=False)
        meta = {k: json.loads(v) for k, v in db.execute("SELECT key, value FROM meta")}
        if meta.get("format") != INDEX_FORMAT:
            db.close()
            raise IndexMissing(f"{self.path} (old format {meta.get('format')}, rebuild it)")
        lengths, doc_source = array("I"), []
        for length, source in db.execute("SELECT length, source FROM docs ORDER BY num"):
            lengths.append(length)
            doc_source.append(source)
        self.db, self.mtime, self.meta = db, mtime, meta
        self.lengths, self.doc_source = lengths, doc_source

    def close(self) -> None:
        if self.db is not None:
            self.db.close()
        self.db = None

    def postings(self, term: str) -> array | None:
        row = self.db.execute("SELECT postings FROM terms WHERE term=?", (term,)).fetchone()
        if not row:
            return None
        arr = array("I")
        arr.frombytes(row[0])
        return arr

    def sources(self) -> list[dict]:
        return [{"name": n, "type": t, "docs": d, "paths": json.loads(p)}
                for n, t, d, p in self.db.execute("SELECT name, type, docs, paths FROM sources ORDER BY name")]

    def search(self, query: str, k: int, source: str | None = None) -> list[dict]:
        allowed = None
        if source:
            ds = self.doc_source
            allowed = lambda doc: ds[doc] == source  # noqa: E731
        hits = bm25.search(bm25.tokenize(query), self.postings, self.lengths, self.meta["avgdl"],
                           max(k, RERANK_DEPTH), allowed, self.meta.get("k1", bm25.K1),
                           self.meta.get("b", bm25.B))
        names = bm25.query_names(query)
        rows = []
        for num, score in hits:
            doc_id, title, src, path, text, kind = self.db.execute(
                "SELECT doc_id, title, source, path, text, kind FROM docs WHERE num=?", (num,)).fetchone()
            if names and bm25.names_of(doc_id, path) & names:
                score *= EXACT_NAME_BOOST
            if kind == "source":
                score *= SOURCE_WEIGHT
            rows.append((score, num, doc_id, title, src, kind, text))
        rows.sort(key=lambda r: (-r[0], r[1]))
        return [{"doc_id": doc_id, "title": title, "source": src, "kind": kind, "score": round(score, 3),
                 "snippet": " ".join(text.split())[:300]}
                for score, _, doc_id, title, src, kind, text in rows[:k]]

    def get(self, doc_id: str) -> dict | None:
        row = self.db.execute("SELECT doc_id, title, source, kind, text, prev, next FROM docs WHERE doc_id=?",
                              (doc_id,)).fetchone()
        if not row:
            return None
        return dict(zip(("doc_id", "title", "source", "kind", "text", "prev", "next"), row))

    def similar_ids(self, doc_id: str, limit: int = 5) -> list[str]:
        """Ids that share the anchor (the same function or section in another path) or the file."""
        def like(text: str) -> str:
            return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        prefix, _, anchor = doc_id.partition("#")
        found: list[str] = []
        patterns = []
        if anchor:
            patterns.append("%#" + like(anchor))
        patterns.append(like(prefix) + "%")
        for pattern in patterns:
            rows = self.db.execute("SELECT doc_id FROM docs WHERE doc_id LIKE ? ESCAPE '\\' LIMIT ?",
                                   (pattern, limit)).fetchall()
            for (other,) in rows:
                if other != doc_id and other not in found:
                    found.append(other)
        return found[:limit]
