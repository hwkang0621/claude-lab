"""Retrieval quality without Claude: recall@5 and MRR@10 over a queries.jsonl file.

Each line: {"id": "...", "query": "...", "kind": "identifier|natural", "lang": "en|ko",
            "relevant": ["man:rtnetlink.7#DESCRIPTION", ...], "source": "man" (optional)}
A query counts as found at rank r if any relevant doc id, or a part of it (#DESCRIPTION~2), is at rank r.
"""
from __future__ import annotations

import json

from .bm25 import section_id
from .service import Service


def load_queries(path: str) -> list[dict]:
    out = []
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            line = line.strip()
            if not line or line.startswith("//"):
                continue
            q = json.loads(line)
            if not q.get("query") or not q.get("relevant"):
                raise ValueError(f"{path}:{n}: needs query and relevant")
            out.append(q)
    return out


def evaluate(service: Service, queries: list[dict]) -> dict:
    opened = service._open()
    if opened:
        raise RuntimeError(opened["message"])
    index = service.index
    rows, groups = [], {}
    missing_ids = []
    for q in queries:
        relevant = set(q["relevant"])
        absent = [d for d in relevant if index.get(d) is None]
        missing_ids += absent
        hits = index.search(q["query"], 10, q.get("source"))
        rank = next((i for i, h in enumerate(hits, 1)
                     if h["doc_id"] in relevant or section_id(h["doc_id"]) in relevant), None)
        row = {"id": q.get("id", q["query"]), "query": q["query"], "kind": q.get("kind", "?"),
               "lang": q.get("lang", "en"), "rank": rank, "top": [h["doc_id"] for h in hits[:3]],
               "relevant_missing_from_index": absent}
        rows.append(row)
        for key in ("all", f"kind={row['kind']}", f"lang={row['lang']}"):
            groups.setdefault(key, []).append(rank)

    def summarize(ranks: list) -> dict:
        n = len(ranks)
        return {"n": n,
                "recall@5": round(sum(1 for r in ranks if r and r <= 5) / n, 3) if n else None,
                "mrr@10": round(sum(1 / r for r in ranks if r and r <= 10) / n, 3) if n else None}

    return {"summary": {k: summarize(v) for k, v in sorted(groups.items())},
            "queries": rows, "relevant_missing_from_index": sorted(set(missing_ids))}
