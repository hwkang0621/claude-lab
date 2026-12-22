#!/usr/bin/env python3
"""Compare dev-docs with plain grep on the same documents (SPEC-003, "dev-docs와 grep").

Questions: plugins/dev-docs/compare/questions.json. Documents: a folder built by compare/corpus.sh.

Configurations, one real `claude -p` run per question and repeat:
  devdocs  the plugin and its index; nothing says where the originals are
  grep     no plugin; one appended system prompt line says where the originals are
  none     no tools and no documents: what the model answers from memory

Commands:
  check CORPUS                     no Claude: every answer is in the documents, the graders accept the sample
                                   answer and reject the wrong one, and how plain search ranks each question
  run CORPUS OUT --runs N ...      real runs, one after another, stopped at --total-budget; writes
                                   OUT/results.jsonl and OUT/<run>.jsonl traces
  report OUT                       tables from OUT/results.jsonl

A run is correct when every fact pattern matches the answer and the source line names a file that holds
it (`none` is judged on facts only). Patterns can misjudge free text, so the report prints every answer
line for reading by hand. Standard library only; run with `python3 -I`.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PLUGIN = os.path.join(ROOT, "plugins", "dev-docs")
QUESTIONS = os.path.join(PLUGIN, "compare", "questions.json")
CONFIGS = ("devdocs", "grep", "none")
KINDS = ("name", "english", "korean")
MODEL = "claude-sonnet-5-5"
RUN_BUDGET = 0.6
SEARCH_TOOL = "mcp__plugin_dev-docs_devdocs__search_docs"

FORMAT = """

문서에서 확인한 내용으로 짧게 답해 줘. 마지막 두 줄은 이 형식으로 써 줘.
답: (핵심만 한 줄)
출처: (근거를 읽은 문서 파일 이름이나 doc_id. 문서를 못 봤으면 '기억')"""

DOCS_LINE = ("개발 문서 원문은 {docs} 아래에 있다: man/ (man 페이지), kernel/ (커널 networking, netlink 문서), "
             "libnl-3.9.0/ (libnl 소스), gir/ (GLib, GObject, GIO 설명 XML).")


def load_questions(path=QUESTIONS):
    with open(path, encoding="utf-8") as f:
        return json.load(f)["questions"]


def squash(text):
    """Letters and digits only, so roff markup, line breaks and JSON escapes don't hide a sentence."""
    text = re.sub(r"\\f(\(..|\[[^\]]*\]|.)", "", text)          # \fB, \fR
    text = re.sub(r"(?m)^\.\\\".*$", "", text)                   # roff comments
    text = re.sub(r"(?m)^\.[A-Z]{1,2}\b", "", text)              # .BR, .I, .IP
    text = text.replace("\\n", " ").replace("\\t", " ")
    return re.sub(r"[^0-9a-z]+", "", text.lower())


# ------------------------------------------------------------------ grading

def split_answer(text):
    """(the "답:" line, the "출처:" line and what follows). Markdown around the labels is ignored."""
    answer = source = ""
    for m in re.finditer(r"(?m)^[\s*_`>-]*답[*_`]*\s*:[*_]*\s*(.*)$", text):
        answer = m.group(1)
    m = None
    for m in re.finditer(r"(?m)^[\s*_`>-]*출처[*_`]*\s*:[*_]*\s*", text):
        pass
    if m:
        source = text[m.end():]
    return answer.strip(), source.strip()


def grade(question, text, config="grep"):
    answer, source = split_answer(text)
    # The one-line answer may leave a detail to the sentences above it, so those count too.
    body = text[:text.rfind("출처")] if source else text
    facts = bool(answer) and all(re.search(p, answer, re.I) or re.search(p, body, re.I) for p in question["facts"])
    cited = bool(source) and any(re.search(p, source, re.I) for p in question["files"]) and "기억" not in source[:6]
    return {"facts": facts, "cited": cited, "correct": facts and (cited or config == "none"),
            "answer": answer, "source": " ".join(source.split())[:200]}


# ------------------------------------------------------------------ reading a run

def result_text(block):
    c = block.get("content")
    if isinstance(c, str):
        return c
    return "\n".join(b.get("text", "") for b in c or [] if isinstance(b, dict))


def read_trace(lines, question):
    """Tool calls in order, when the evidence first showed up, tokens, turns, cost and the final text."""
    calls, by_id = [], {}
    out = {"cost": 0.0, "turns": 0, "tokens": 0, "text": "", "end": "no result"}
    needle = squash(question.get("evidence") or "")
    for line in lines:
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        content = (ev.get("message") or {}).get("content") if isinstance(ev.get("message"), dict) else None
        if ev.get("type") == "assistant":
            for b in content or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    call = {"tool": b.get("name", "?"), "input": b.get("input") or {}, "evidence": False, "size": 0}
                    by_id[b.get("id")] = call
                    calls.append(call)
        elif ev.get("type") == "user" and isinstance(content, list):
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("tool_use_id") in by_id:
                    text = result_text(b)
                    call = by_id[b["tool_use_id"]]
                    call["size"] = len(text)
                    call["evidence"] = bool(needle) and needle in squash(text)
                    if call["tool"] == SEARCH_TOOL:
                        call["ids"] = re.findall(r'"doc_id"\s*:\s*"([^"]+)"', text)
        elif ev.get("type") == "result":
            out["cost"] = float(ev.get("total_cost_usd") or 0)
            out["turns"] += int(ev.get("num_turns") or 0)
            out["end"] = ev.get("subtype", "")
            if isinstance(ev.get("result"), str):
                out["text"] = ev["result"]
            out["tokens"] = sum(int(u.get(k) or 0) for u in (ev.get("modelUsage") or {}).values()
                                for k in ("inputTokens", "outputTokens", "cacheReadInputTokens",
                                          "cacheCreationInputTokens"))
    out["calls"] = calls
    return out


def search_steps(calls, has_evidence):
    """How the search went. has_evidence(doc_id) says whether that chunk holds the answer.

    first_hit: the first search listed the right chunk. searches_to_hit: number of searches until one did
    (None: never). seen_at: the tool call in which the evidence text was first read (None: never)."""
    searches = [c for c in calls if c["tool"] == SEARCH_TOOL]
    to_hit = next((n for n, c in enumerate(searches, 1) if any(has_evidence(i) for i in c.get("ids", []))), None)
    seen = next((n for n, c in enumerate(calls, 1) if c["evidence"]), None)
    return {"searches": len(searches), "first_hit": to_hit == 1, "searches_to_hit": to_hit, "seen_at": seen}


def used_web(calls):
    return any(c["tool"] in ("WebFetch", "WebSearch") or
               (c["tool"] == "Bash" and re.search(r"\b(curl|wget)\b|https?://", str(c["input"].get("command", ""))))
               for c in calls)


def show_calls(calls):
    parts = []
    for c in calls:
        i = c["input"]
        what = i.get("command") or i.get("query") or i.get("doc_id") or i.get("file_path") or i.get("skill") or ""
        parts.append("%s(%s)%s" % (c["tool"].rsplit("__", 1)[-1], " ".join(str(what).split())[:110],
                                   "*" if c["evidence"] else ""))
    return " > ".join(parts) or "(no tools)"


# ------------------------------------------------------------------ the index, for "did the search find it"

def open_service(corpus):
    sys.path.insert(0, os.path.join(PLUGIN, "server"))
    from devdocs.service import Service  # noqa: E402
    service = Service(os.path.join(corpus, "index"))
    missing = service._open()
    if missing:
        raise SystemExit("no index in %s; run compare/corpus.sh first" % corpus)
    return service


def evidence_test(service, question):
    needle = squash(question.get("evidence") or "")
    cache = {}

    def has(doc_id):
        if doc_id not in cache:
            doc = service.index.get(doc_id)
            cache[doc_id] = bool(needle and doc) and needle in squash(doc["text"])
        return cache[doc_id]
    return has


# ------------------------------------------------------------------ commands

def doc_files(corpus):
    for base, _, names in os.walk(os.path.join(corpus, "docs")):
        for n in names:
            yield os.path.join(base, n)


def check(corpus):
    questions = load_questions()
    texts = {}
    for path in doc_files(corpus):
        with open(path, encoding="utf-8", errors="replace") as f:
            texts[os.path.relpath(path, corpus)] = f.read()
    squashed = {p: squash(t) for p, t in texts.items()}
    service = open_service(corpus)
    ok = True
    print("| question | kind | answer found in | plain search rank |")
    print("|---|---|---|---|")
    for q in questions:
        problems = []
        if q.get("absent"):
            where = [p for p, t in texts.items() if q["absent"] in t]
            if where:
                problems.append("%s should be absent, found in %s" % (q["absent"], where[0]))
            shown, rank = "(absent)", "-"
        else:
            needle = squash(q["evidence"])
            where = [p for p, t in squashed.items() if needle in t]
            if not where:
                problems.append("evidence not in the documents")
            elif not any(re.search(f, p, re.I) for f in q["files"] for p in where):
                problems.append("evidence only in files the grader does not accept: %s" % where[:3])
            has = evidence_test(service, q)
            if not any(has(r[0]) for r in service.index.db.execute("SELECT doc_id FROM docs")):
                problems.append("evidence not in the index")
            hits = service.index.search(q["question"], 20)
            rank = next((str(n) for n, h in enumerate(hits, 1) if has(h["doc_id"])), "not in 20")
            shown = ", ".join(where[:2])
        if not grade(q, q["good"])["correct"]:
            problems.append("the grader rejects the sample answer")
        if grade(q, q["wrong"])["correct"]:
            problems.append("the grader accepts the wrong answer")
        print("| %s | %s | %s | %s |" % (q["id"], q["kind"], shown, rank))
        for p in problems:
            ok = False
            print("PROBLEM %s: %s" % (q["id"], p))
    print("CHECK %s" % ("ok" if ok else "BAD"))
    return ok


def command(config, question, corpus, model=MODEL):
    cmd = ["claude", "-p", question["question"] + FORMAT, "--model", model, "--max-budget-usd", str(RUN_BUDGET),
           "--no-session-persistence", "--output-format", "stream-json", "--verbose"]
    if config == "none":
        return cmd + ["--tools", ""]
    cmd += ["--tools", "Bash,Read,Skill,ToolSearch", "--dangerously-skip-permissions"]
    if config == "grep":
        cmd += ["--append-system-prompt", DOCS_LINE.format(docs=os.path.join(os.path.abspath(corpus), "docs"))]
    else:
        cmd += ["--plugin-dir", PLUGIN]
    return cmd


def plan(questions, runs, configs):
    """(question, config, repeat) in an order that alternates configurations; `none` runs once."""
    for r in range(1, runs + 1):
        for q in questions:
            for c in configs:
                if c != "none" or r == 1:
                    yield q, c, r


def run(corpus, out, runs, configs, only, total_budget):
    questions = [q for q in load_questions() if not only or q["id"] in only]
    unknown = set(only) - {q["id"] for q in questions}
    if unknown or not questions:
        raise SystemExit("unknown questions: %s" % ", ".join(sorted(unknown)))
    os.makedirs(out, exist_ok=True)
    service = open_service(corpus)
    env = dict(os.environ, DEV_DOCS_INDEX=os.path.join(os.path.abspath(corpus), "index"))
    spent, failed = 0.0, 0
    with open(os.path.join(out, "results.jsonl"), "w", encoding="utf-8") as results:
        for q, config, repeat in plan(questions, runs, configs):
            if spent >= total_budget:
                print("STOPPED at the total budget: $%.2f of $%.2f" % (spent, total_budget))
                return 1
            name = "%s-%s-%d" % (q["id"], config, repeat)
            with tempfile.TemporaryDirectory(prefix="docs-compare-") as work:
                try:
                    p = subprocess.run(command(config, q, corpus), cwd=work, env=env, stdin=subprocess.DEVNULL,
                                       capture_output=True, text=True, errors="replace", timeout=600)
                    stdout, stderr = p.stdout, p.stderr
                except subprocess.TimeoutExpired as e:
                    stdout = (e.stdout or b"").decode("utf-8", "replace") if isinstance(e.stdout, bytes) else e.stdout or ""
                    stderr = "timed out"
            with open(os.path.join(out, name + ".jsonl"), "w", encoding="utf-8") as f:
                f.write(stdout)
            t = read_trace(stdout.splitlines(), q)
            row = {"question": q["id"], "kind": q["kind"], "config": config, "repeat": repeat}
            row.update({k: t[k] for k in ("cost", "turns", "tokens", "end")})
            row.update(grade(q, t["text"], config))
            row.update(search_steps(t["calls"], evidence_test(service, q)))
            row.update(tool_calls=len(t["calls"]), read_chars=sum(c["size"] for c in t["calls"]),
                       web=used_web(t["calls"]), plugin_used=any("devdocs" in c["tool"] for c in t["calls"]),
                       path=show_calls(t["calls"]))
            spent += t["cost"]
            results.write(json.dumps(row, ensure_ascii=False) + "\n")
            results.flush()
            print("RUN %s correct=%s facts=%s cited=%s cost=$%.3f turns=%d tokens=%d end=%s%s" % (
                name, row["correct"], row["facts"], row["cited"], row["cost"], row["turns"], row["tokens"], row["end"],
                " WEB" if row["web"] else ""))
            print("  답: %s\n  출처: %s\n  %s" % (row["answer"], row["source"], row["path"]))
            if t["end"] != "success":
                print("  stderr: %s\n  text: %s" % (stderr.strip()[-400:], t["text"][-400:]))
            sys.stdout.flush()
            failed = 0 if t["end"] == "success" else failed + 1
            if failed == 3:
                print("STOPPED: three runs in a row did not finish (usage limit or sign-in?)")
                return 1
    print("SPENT $%.2f" % spent)
    return 0


def mean(values):
    values = list(values)
    return sum(values) / len(values) if values else 0.0


def report(rows):
    out = ["### Correct, cost and turns", "", "| configuration | kind | runs | correct | facts only | cost | turns | tokens |",
           "|---|---|---|---|---|---|---|---|"]
    for c in CONFIGS:
        for kind in KINDS + ("all",):
            part = [r for r in rows if r["config"] == c and kind in (r["kind"], "all")]
            if part:
                out.append("| %s | %s | %d | %d | %d | $%.3f | %.1f | %d |" % (
                    c, kind, len(part), sum(r["correct"] for r in part), sum(r["facts"] for r in part),
                    mean(r["cost"] for r in part), mean(r["turns"] for r in part), mean(r["tokens"] for r in part)))
    a = [r for r in rows if r["config"] == "devdocs"]
    b = [r for r in rows if r["config"] == "grep"]
    if a and b:
        def change(key):
            base = mean(r[key] for r in b)
            return "%+.0f%%" % (100 * (mean(r[key] for r in a) / base - 1)) if base else "-"
        out += ["", "devdocs against grep: correct %d/%d and %d/%d, cost %s, turns %s, tokens %s." % (
            sum(r["correct"] for r in a), len(a), sum(r["correct"] for r in b), len(b),
            change("cost"), change("turns"), change("tokens"))]
        gaps = []
        for key in ("cost", "turns"):
            for rs, name in ((a, "devdocs"), (b, "grep")):
                pairs = {}
                for r in rs:
                    pairs.setdefault(r["question"], []).append(r[key])
                diffs = [abs(v[0] - v[1]) for v in pairs.values() if len(v) == 2]
                if diffs and mean(r[key] for r in rs):
                    gaps.append("%s %s %.0f%%" % (name, key, 100 * mean(diffs) / mean(r[key] for r in rs)))
        if gaps:
            out.append("Average gap between the two repeats of a question: %s." % ", ".join(gaps))
    if a:
        out += ["", "### devdocs searches", "",
                "| kind | runs | used the plugin | first search found it | searches until found | never found |",
                "|---|---|---|---|---|---|"]
        for kind in KINDS:
            part = [r for r in a if r["kind"] == kind and r["question"] != "name-4"]
            if part:
                found = [r["searches_to_hit"] for r in part if r["searches_to_hit"]]
                out.append("| %s | %d | %d | %d | %.1f | %d |" % (
                    kind, len(part), sum(r["plugin_used"] for r in part), sum(r["first_hit"] for r in part),
                    mean(found), len(part) - len(found)))
    out += ["", "### Every question", "", "| question | " + " | ".join(CONFIGS) + " |", "|---|" + "---|" * len(CONFIGS)]
    for q in dict.fromkeys(r["question"] for r in rows):
        cells = []
        for c in CONFIGS:
            rs = [r for r in rows if r["question"] == q and r["config"] == c]
            cells.append("; ".join("%s $%.2f %dt" % ("O" if r["correct"] else "X", r["cost"], r["turns"]) for r in rs) or "-")
        out.append("| %s | %s |" % (q, " | ".join(cells)))
    web = [r for r in rows if r["web"]]
    if web:
        out += ["", "Runs that touched the internet: " + ", ".join(
            "%s-%s-%d" % (r["question"], r["config"], r["repeat"]) for r in web)]
    out += ["", "Total: %d runs, $%.2f" % (len(rows), sum(r["cost"] for r in rows))]
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("check")
    a.add_argument("corpus")
    a = sub.add_parser("run")
    a.add_argument("corpus")
    a.add_argument("out")
    a.add_argument("--runs", type=int, default=2, choices=range(1, 5))
    a.add_argument("--configs", nargs="+", choices=CONFIGS, default=list(CONFIGS))
    a.add_argument("--only", nargs="*", default=[], help="question ids; default all")
    a.add_argument("--total-budget", type=float, default=8.0, help="stop starting runs once this much is spent")
    a = sub.add_parser("report")
    a.add_argument("out")
    args = p.parse_args(argv)
    if args.cmd == "check":
        return 0 if check(args.corpus) else 1
    if args.cmd == "run":
        return run(args.corpus, args.out, args.runs, args.configs, args.only, args.total_budget)
    with open(os.path.join(args.out, "results.jsonl"), encoding="utf-8") as f:
        print(report([json.loads(line) for line in f if line.strip()]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
