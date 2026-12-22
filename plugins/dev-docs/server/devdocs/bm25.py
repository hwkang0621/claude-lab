"""Tokenizer and BM25 scoring (Okapi BM25, k1=1.2, b=0.75 to start)."""
from __future__ import annotations

import heapq
import math
import re
from array import array
from typing import Callable, Iterable

K1 = 1.2
B = 0.75
TITLE_WEIGHT = 3  # title tokens are counted this many times

_WORD = re.compile(r"[A-Za-z0-9_]+")
STOPWORDS = frozenset("""
a an and are as at be been but by can do does for from has have how i if in into is it its
may must not of on or should so such than that the their then there these this those to
was were what when where which while who will with would you your
""".split())


def tokenize(text: str) -> list[str]:
    """Lowercase words. An identifier with '_' counts whole and by its parts:
    rtnl_link_get_kernel -> rtnl_link_get_kernel, rtnl, link, get, kernel.
    Hangul and other scripts are skipped (stage 1 matches Korean questions by their identifiers only).
    """
    out: list[str] = []
    for m in _WORD.finditer(text):
        word = m.group().lower().strip("_")
        if not word:
            continue
        if "_" in word:
            out.append(word)
            for part in word.split("_"):
                if len(part) > 1 and part not in STOPWORDS:
                    out.append(part)
        elif len(word) > 1 and word not in STOPWORDS:
            out.append(word)
    return out


def query_names(query: str) -> set[str]:
    """Words of the query that could be a name: g_dbus_proxy_call, RTM_NEWLINK, waitpid."""
    return {m.group().lower() for m in _WORD.finditer(query) if len(m.group()) >= 3}


_PART_SUFFIX = re.compile(r"~\d+$")  # part of a long section: #DESCRIPTION~2
_DUP_SUFFIX = re.compile(r"-\d+$")


def section_id(doc_id: str) -> str:
    """The id of the whole section a part belongs to."""
    return _PART_SUFFIX.sub("", doc_id)


def names_of(doc_id: str, path: str) -> set[str]:
    """What a chunk is named: its anchor (function, type, macro) and, for man pages, the page name."""
    anchor = _DUP_SUFFIX.sub("", section_id(doc_id).rsplit("#", 1)[-1]).lower()
    names = {anchor}
    base = path.rsplit("/", 1)[-1]
    if "." in base and base.rsplit(".", 1)[1][:1] in "123456789":  # man page file name: waitpid.2
        names.add(base.rsplit(".", 1)[0].lower())
    return names


def doc_terms(title: str, text: str) -> list[str]:
    return tokenize(title) * TITLE_WEIGHT + tokenize(text)


class Builder:
    """Collect postings in memory: term -> array of (doc number, term frequency) pairs."""

    def __init__(self) -> None:
        self.postings: dict[str, array] = {}
        self.lengths = array("I")

    def add(self, terms: list[str]) -> int:
        doc = len(self.lengths)
        counts: dict[str, int] = {}
        for t in terms:
            counts[t] = counts.get(t, 0) + 1
        for t, tf in counts.items():
            arr = self.postings.get(t)
            if arr is None:
                arr = self.postings[t] = array("I")
            arr.append(doc)
            arr.append(tf)
        self.lengths.append(len(terms))
        return doc

    @property
    def avgdl(self) -> float:
        return (sum(self.lengths) / len(self.lengths)) if self.lengths else 0.0


def idf(n_docs: int, df: int) -> float:
    return math.log(1 + (n_docs - df + 0.5) / (df + 0.5))


def search(query_terms: Iterable[str], postings_of: Callable[[str], array | None], lengths: array,
           avgdl: float, k: int, allowed: Callable[[int], bool] | None = None,
           k1: float = K1, b: float = B) -> list[tuple[int, float]]:
    """Return the top k (doc number, score) pairs, best first."""
    n = len(lengths)
    if n == 0 or avgdl <= 0:
        return []
    scores: dict[int, float] = {}
    for term in dict.fromkeys(query_terms):  # unique, keep order
        post = postings_of(term)
        if not post:
            continue
        df = len(post) // 2
        w = idf(n, df)
        for i in range(0, len(post), 2):
            doc, tf = post[i], post[i + 1]
            if allowed is not None and not allowed(doc):
                continue
            norm = k1 * (1 - b + b * lengths[doc] / avgdl)
            scores[doc] = scores.get(doc, 0.0) + w * tf * (k1 + 1) / (tf + norm)
    return heapq.nlargest(k, scores.items(), key=lambda kv: (kv[1], -kv[0]))
