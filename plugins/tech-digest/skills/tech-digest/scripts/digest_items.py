#!/usr/bin/env python3
"""Turn feed items, release notes or pasted messages into a clean, tagged item list for a digest.

Reads RSS 2.0 or Atom XML, or plain text (numbered lists, Slack messages, "title URL" lines), from files,
stdin ("-") or https feeds (--fetch). It keeps items inside the digest window, drops CI noise and empty
merges, merges duplicates (same link or same release version), tags each item with a topic and marks the
ones that may break existing code. The skill writes the digest from this output; it never invents items.

Python 3 standard library only.

  digest_items.py items.txt
  digest_items.py --period weekly --until 2026-12-13 kdist.xml releases.atom
  digest_items.py --fetch https://www.kernel.org/feeds/kdist.xml --period weekly --json
  cat pasted.txt | digest_items.py -

Exit 0 with items, 1 when nothing item-like was found, 2 on bad arguments or a failed fetch.
"""
import argparse
import datetime as dt
import email.utils
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET

MAX_FETCH_BYTES = 4 * 1024 * 1024
URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")
VERSION_RE = re.compile(r"\bv?(\d+\.\d+(?:\.\d+)?(?:-rc\d+)?)\b")

# topic -> patterns (lower-case text). Order matters: first match is the main topic.
TOPICS = [
    ("net-next", [r"\bnet-next\b", r"merge window"]),
    ("mobile-datapath", [r"\bclat\b", r"\bclatd\b", r"\b464xlat\b", r"\bnat46\b", r"\bnat64\b", r"\brmnet\b",
                         r"\bqmi\b", r"\bwwan\b", r"\bmhi\b", r"\bpdn\b", r"\bcellular\b", r"\bmodem\b"]),
    ("netfilter", [r"\bnftables\b", r"\bnf_tables\b", r"\bnft\b", r"\biptables\b", r"\bip6tables\b", r"\bxtables\b",
                   r"\bnetfilter\b", r"\bconntrack\b"]),
    ("ebpf", [r"\bebpf\b", r"\bbpf\b", r"\blibbpf\b", r"\bbpftool\b", r"\bxdp\b", r"\bbpf-next\b"]),
    ("netlink", [r"\bnetlink\b", r"\brtnetlink\b", r"\bgenetlink\b", r"\blibnl\b", r"\bnl80211\b"]),
    ("iproute2", [r"\biproute2\b", r"\bip (?:route|link|addr|neigh|rule)\b", r"`ip\b", r"\btc\b", r"\bbridge\b"]),
    ("kernel-release", [r"\b\d+\.\d+(?:\.\d+)?(?:-rc\d+)?\s*:\s*(?:mainline|stable|longterm|linux-next)\b",
                        r"\blinux \d+\.\d+", r"\bkernel\b"]),
    ("systemd-networkd", [r"\bsystemd-networkd\b", r"\bnetworkd\b", r"\bsystemd\b"]),
    ("gdbus", [r"\bgdbus\b", r"\bgvariant\b", r"\bglib\b", r"\bd-bus\b", r"\bdbus\b"]),
    ("selinux", [r"\bselinux\b", r"\brefpolicy\b", r"\bavc\b"]),
    ("yocto", [r"\byocto\b", r"\bbitbake\b", r"\bopenembedded\b", r"\bpoky\b"]),
    # Before claude-code: A2A release notes talk about agent "skills", which claude-code would match first.
    ("ai-agents", [r"\ba2a\b", r"\bagent2agent\b", r"\bmodelcontextprotocol\b", r"\bagent protocol\b"]),
    ("claude-code", [r"\bclaude code\b", r"\bclaude-code\b", r"\bskills?\b", r"\bplugins?\b", r"\bhooks?\b",
                     r"\bsubagents?\b", r"\bbedrock\b", r"\bmcp\b"]),
]

BREAKING = [
    r"\bbreak(?:s|ing)?\b", r"\bincompatib", r"\bremoved?\b", r"\bdeprecat", r"\bno longer\b",
    r"\brenamed?\b", r"\bnow (?:prints|requires|defaults|returns|fails)\b", r"\bby default\b",
    r"\bnet-next is closed\b", r"\bnet-next (?:is )?closed\b", r"\bmerge window\b", r"\b\d+\.\d+\s*:\s*mainline\b",
    r"\bsecurity\b", r"\bcve-\d{4}-\d+\b",
]

NOISE = [
    (r"\bci[- ]?bot\b|\bgithub-actions\b|\bbuildbot\b|\bjenkins\b", "ci-bot"),
    (r"\bbuild #?\d+ (?:passed|succeeded|failed|fixed)\b|\bpipeline #?\d+\b|\bworkflow run\b", "ci-result"),
    (r"\bdependabot\b|\brenovate\[bot\]|\[bot\]", "bot"),
    (r"^\s*merge (?:branch|pull request|remote-tracking branch|tag)\b", "empty-merge"),
]

TEXT_ITEM_RE = re.compile(r"^\s*(?:\d+[.)]|[-*•])\s+(.*\S)\s*$")
DATE_IN_TEXT_RE = re.compile(r"\b(20\d\d-\d\d-\d\d)\b")


def _lower(s):
    return (s or "").lower()


def _local(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def parse_date(s):
    """Return an aware datetime (UTC) or None."""
    if not s:
        return None
    s = s.strip()
    try:
        d = email.utils.parsedate_to_datetime(s)
        if d is not None:
            return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError, IndexError):
        pass
    try:
        d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone.utc)
    except ValueError:
        return None


def _text(el):
    return "".join(el.itertext()).strip() if el is not None else ""


def parse_xml(data, source_name):
    root = ET.fromstring(data)
    items = []
    kind = _local(root.tag)
    if kind == "rss" or kind == "RDF":
        channel_title = ""
        for el in root.iter():
            if _local(el.tag) == "channel":
                for c in el:
                    if _local(c.tag) == "title":
                        channel_title = _text(c)
                break
        for it in root.iter():
            if _local(it.tag) != "item":
                continue
            f = {_local(c.tag): c for c in it}
            title = _text(f.get("title"))
            link = _text(f.get("link")) or _text(f.get("guid"))
            date = parse_date(_text(f.get("pubDate")) or _text(f.get("date")))
            desc = re.sub(r"<[^>]+>", " ", _text(f.get("description")))
            items.append(make_item(title, link, date, channel_title or source_name, desc))
    elif kind == "feed":
        feed_title = ""
        for c in root:
            if _local(c.tag) == "title":
                feed_title = _text(c)
        for e in root:
            if _local(e.tag) != "entry":
                continue
            title, link, date, summary = "", "", None, ""
            for c in e:
                t = _local(c.tag)
                if t == "title":
                    title = _text(c)
                elif t == "link" and (c.get("rel") in (None, "alternate")) and not link:
                    link = c.get("href", "")
                elif t in ("updated", "published") and date is None:
                    date = parse_date(_text(c))
                elif t in ("summary", "content") and not summary:
                    summary = re.sub(r"<[^>]+>", " ", _text(c))
            items.append(make_item(title, link, date, feed_title or source_name, summary))
    else:
        raise ValueError(f"unknown XML root <{kind}>")
    return items


def parse_text(data, source_name):
    """Numbered or bulleted lists, pasted chat messages, or "title URL" lines.

    An item starts at a list marker, at the first line after a blank line, or at a line with a link when the
    current item already has one. Other lines continue the current item.
    """
    items = []
    cur = None
    for raw in data.splitlines():
        line = raw.strip()
        if not line:
            cur = None
            continue
        m = TEXT_ITEM_RE.match(line)
        url_m = URL_RE.search(line)
        starts = m is not None or cur is None or (url_m is not None and cur["url"])
        if not starts:
            cur["text"] = (cur["text"] + " " + line).strip()
            if not cur["url"] and url_m:
                cur["url"] = url_m.group(0).rstrip(".,;")
            continue
        body = m.group(1) if m else line
        url = url_m.group(0).rstrip(".,;") if url_m else ""
        title = URL_RE.sub("", body).strip(" -\u2013\u2014:|") if url else body
        dm = DATE_IN_TEXT_RE.search(body)
        date = parse_date(dm.group(1)) if dm else None
        cur = make_item(title, url, date, source_name, "")
        items.append(cur)
    return items


def make_item(title, url, date, source, text):
    return {"title": re.sub(r"\s+", " ", title or "").strip(), "url": (url or "").strip(), "date": date,
            "source": source, "text": re.sub(r"\s+", " ", text or "").strip()}


def parse_any(data, source_name):
    stripped = data.lstrip("﻿ \t\r\n")
    if stripped.startswith("<?xml") or re.match(r"<(?:rss|feed|rdf:RDF)\b", stripped):
        return parse_xml(stripped.encode("utf-8"), source_name)
    return parse_text(data, source_name)


MERGE_HEAD_RE = re.compile(
    r"^\s*merge (?:branch|pull request|remote-tracking branch|tag)\s+(?:#\d+\s+)?(?:'[^']*'|\"[^\"]*\"|\S+)"
    r"(?:\s+of\s+\S+)?(?:\s+(?:from|into)\s+\S+)?", re.I)


def _merge_description(item):
    """What a merge line says beyond 'Merge branch X (of Y) (into Z)' and '(no description)'."""
    rest = MERGE_HEAD_RE.sub("", re.sub(r"^[\w.-]{1,30}:\s*", "", item["title"]))
    rest = re.sub(r"\(no description\)", "", rest + " " + item["text"], flags=re.I)
    return rest.strip(" .:;-")


def classify(item):
    hay = _lower(" ".join([item["title"], item["text"]]))
    for pat, reason in NOISE:
        target = _lower(re.sub(r"^[\w.-]{1,30}:\s*", "", item["title"])) if reason == "empty-merge" else hay
        if re.search(pat, target):
            if reason == "empty-merge" and len(_merge_description(item)) > 20:
                continue
            item["drop"] = reason
            return item
    if not item["title"]:
        item["drop"] = "empty"
        return item
    topic = None
    topic_hay = hay + " " + _lower(item["source"])
    for name, pats in TOPICS:
        if any(re.search(p, topic_hay) for p in pats):
            topic = name
            break
    item["topic"] = topic or "other"
    item["breaking"] = any(re.search(p, hay) for p in BREAKING)
    vm = VERSION_RE.search(item["title"])
    item["version"] = vm.group(1) if vm and topic in ("kernel-release", "claude-code", "iproute2", "systemd-networkd",
                                                      "yocto", "gdbus", "selinux") else ""
    return item


def dedupe(items):
    out, seen_url, seen_ver = [], {}, {}
    for it in items:
        key_url = it["url"].rstrip("/").lower()
        key_ver = (it.get("topic"), it.get("version")) if it.get("version") else None
        prev = seen_url.get(key_url) if key_url else None
        if prev is None and key_ver:
            prev = seen_ver.get(key_ver)
        if prev is not None:
            prev.setdefault("also", []).append(it["url"] or it["source"])
            prev["breaking"] = prev["breaking"] or it["breaking"]
            continue
        if key_url:
            seen_url[key_url] = it
        if key_ver:
            seen_ver[key_ver] = it
        out.append(it)
    return out


def window(period, since, until, now):
    end = until or now
    if since:
        start = since
    else:
        start = end - dt.timedelta(days=7 if period == "weekly" else 1)
    return start, end


def day_arg(s, end_of_day=False):
    d = dt.date.fromisoformat(s)
    t = dt.time(23, 59, 59) if end_of_day else dt.time(0, 0)
    return dt.datetime.combine(d, t, tzinfo=dt.timezone.utc)


def fetch(url):
    if not url.startswith("https://"):
        raise ValueError(f"only https:// feeds can be fetched: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "tech-digest/0.3 (+feed reader)"})
    with urllib.request.urlopen(req, timeout=20) as r:  # noqa: S310 (https only)
        data = r.read(MAX_FETCH_BYTES + 1)
    if len(data) > MAX_FETCH_BYTES:
        raise ValueError(f"feed larger than {MAX_FETCH_BYTES} bytes: {url}")
    return data.decode("utf-8", errors="replace")


def build(inputs, period="daily", since=None, until=None, now=None):
    """inputs: list of (source_name, text). Returns the result dict."""
    now = now or dt.datetime.now(dt.timezone.utc)
    start, end = window(period, since, until, now)
    parsed, errors = [], []
    for name, data in inputs:
        try:
            parsed.extend(parse_any(data, name))
        except (ET.ParseError, ValueError) as e:
            errors.append(f"{name}: {e}")
    kept, dropped, outside = [], [], []
    for it in parsed:
        classify(it)
        if it.get("drop"):
            dropped.append(it)
        elif it["date"] is not None and not (start <= it["date"] <= end):
            outside.append(it)
        else:
            kept.append(it)
    kept = dedupe(kept)
    rank = {n: i for i, (n, _) in enumerate(TOPICS)}
    kept.sort(key=lambda i: (not i["breaking"], i["topic"] == "other", rank.get(i["topic"], 99)))
    iy, iw, _ = end.date().isocalendar()
    return {"period": period, "window": [start.date().isoformat(), end.date().isoformat()],
            "iso_week": f"{iy}-W{iw:02d}",
            "items": kept, "dropped": dropped, "outside_window": outside, "errors": errors,
            "parsed": len(parsed)}


def _ser(it):
    d = {k: v for k, v in it.items() if k != "date"}
    d["date"] = it["date"].date().isoformat() if it["date"] else None
    return d


def render_text(res):
    lines = [f"window: {res['window'][0]} .. {res['window'][1]} ({res['period']}, ISO week {res['iso_week']}); "
             f"parsed {res['parsed']}, kept {len(res['items'])}, dropped {len(res['dropped'])}, "
             f"outside window {len(res['outside_window'])}"]
    if res["items"]:
        lines.append("")
        lines.append("ITEMS (breaking first; only these go in the digest)")
        for n, it in enumerate(res["items"], 1):
            flag = " BREAKING?" if it["breaking"] else ""
            date = it["date"].date().isoformat() if it["date"] else "no date"
            ver = f" v{it['version']}" if it["version"] else ""
            lines.append(f"{n}. [{it['topic']}{ver}{flag}] {it['title']} ({date})")
            lines.append(f"   link: {it['url'] or 'NONE GIVEN - write the item without a link'}")
            if it["text"]:
                lines.append(f"   text: {it['text'][:300]}")
            if it.get("also"):
                lines.append(f"   also posted: {', '.join(it['also'])}")
    else:
        lines.append("")
        lines.append("ITEMS: none in the window - say in one line that nothing matters.")
    if res["dropped"]:
        lines.append("")
        lines.append("DROPPED (noise; leave out)")
        for it in res["dropped"]:
            lines.append(f"- {it['drop']}: {it['title'] or it['text'][:80]}")
    if res["outside_window"]:
        lines.append("")
        lines.append("OUTSIDE WINDOW (leave out)")
        for it in res["outside_window"]:
            lines.append(f"- {it['date'].date().isoformat()}: {it['title']}")
    if res["errors"]:
        lines.append("")
        lines.append("ERRORS")
        lines.extend(f"- {e}" for e in res["errors"])
    return "\n".join(lines)


def _utf8_stdio():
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


def main(argv=None):
    _utf8_stdio()
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("files", nargs="*", help="files to read, or - for stdin")
    ap.add_argument("--fetch", action="append", default=[], metavar="URL", help="https RSS/Atom feed to read")
    ap.add_argument("--period", choices=["daily", "weekly"], default="daily")
    ap.add_argument("--since", help="first day of the window, YYYY-MM-DD (default: 1 or 7 days before --until)")
    ap.add_argument("--until", help="last day of the window, YYYY-MM-DD (default: now)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    a = ap.parse_args(argv)
    try:
        since = day_arg(a.since) if a.since else None
        until = day_arg(a.until, end_of_day=True) if a.until else None
    except ValueError as e:
        print(f"bad date: {e}", file=sys.stderr)
        return 2
    if not a.files and not a.fetch:
        a.files = ["-"]
    inputs = []
    for f in a.files:
        if f == "-":
            inputs.append(("stdin", sys.stdin.read()))
        else:
            with open(f, encoding="utf-8", errors="replace") as fh:
                inputs.append((f, fh.read()))
    for u in a.fetch:
        try:
            inputs.append((u, fetch(u)))
        except Exception as e:  # network, TLS, size, scheme
            print(f"fetch failed: {u}: {e}", file=sys.stderr)
            return 2
    res = build(inputs, a.period, since, until)
    if a.json:
        out = dict(res)
        for k in ("items", "dropped", "outside_window"):
            out[k] = [_ser(i) for i in res[k]]
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(render_text(res))
    return 0 if res["parsed"] else 1


if __name__ == "__main__":
    sys.exit(main())
