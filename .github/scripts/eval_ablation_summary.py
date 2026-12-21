#!/usr/bin/env python3
"""Summarize a `claude plugin eval --ablation with-without` run as a Markdown table (SPEC-003).

Reads aggregate-result.json (written to --output-dir). Its layout is not documented. Known so far:
cases[i].arms.<arm>[j] is one run with a numeric "score" and a trace path ("tracePath"). Every other
field is looked up under several likely names (camelCase and snake_case), and tokens, turns and tool
calls fall back to the run's trace.jsonl (kept with --keep-temp). What was found is printed with
--fields, so the first real run shows the layout.

Graders listed with --exclude-grader (e.g. a format check such as "verdict") and graders marked
with-only are left out of a recomputed score, when the run lists its graders; otherwise the run's
own score is used and the table says so.

Usage: eval_ablation_summary.py RESULT_JSON [--plugin NAME] [--exclude-grader NAME ...] [--fields]
Standard library only; run with `python3 -I`.
"""
import argparse
import json
import sys

COST_KEYS = ("costUsd", "cost_usd", "totalCostUsd", "total_cost_usd", "cost")
TURN_KEYS = ("numTurns", "num_turns", "turns")
TRACE_KEYS = ("tracePath", "trace_path")
GRADER_LIST_KEYS = ("graders", "grades", "graderResults", "grader_results", "results")
USAGE_KEYS = ("usage", "tokenUsage", "token_usage")
IN_KEYS = ("inputTokens", "input_tokens")
OUT_KEYS = ("outputTokens", "output_tokens")
CACHE_KEYS = ("cacheReadInputTokens", "cache_read_input_tokens",
              "cacheCreationInputTokens", "cache_creation_input_tokens")

# SPEC-003 starting values.
KEEP_SCORE = 0.10
KEEP_SAVING = 0.15
SHRINK_GROWTH = 0.20
BORDER_SCORE = 0.05
BORDER_SAVING = 0.10


def first_number(node, keys):
    for k in keys:
        v = node.get(k)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return float(v), k
    return None, None


def usage_tokens(usage):
    """(input + cache, output) from a usage dict, or None."""
    if not isinstance(usage, dict):
        return None
    i, _ = first_number(usage, IN_KEYS)
    o, _ = first_number(usage, OUT_KEYS)
    if i is None and o is None:
        return None
    cache = sum(first_number(usage, (k,))[0] or 0 for k in CACHE_KEYS)
    return (i or 0) + cache, o or 0


def from_trace(path):
    """Tokens (in, out), assistant turns and tool calls from a trace.jsonl, or None."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
    except (OSError, TypeError):
        return None
    usage_by_msg, tools = {}, set()
    anon = 0
    for line in lines:
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if not isinstance(ev, dict) or ev.get("type") != "assistant":
            continue
        msg = ev.get("message")
        if not isinstance(msg, dict):
            continue
        mid = msg.get("id")
        if not mid:
            anon += 1
            mid = f"anon-{anon}"
        u = usage_tokens(msg.get("usage"))
        if u is not None:
            usage_by_msg[mid] = u  # a streamed message repeats; the last line wins
        else:
            usage_by_msg.setdefault(mid, (0, 0))
        for block in msg.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                tools.add(block.get("id") or f"{mid}-{len(tools)}")
    if not usage_by_msg:
        return None
    tin = sum(u[0] for u in usage_by_msg.values())
    tout = sum(u[1] for u in usage_by_msg.values())
    return (tin, tout), len(usage_by_msg), len(tools)


def grader_list(run):
    for k in GRADER_LIST_KEYS:
        v = run.get(k)
        if isinstance(v, list) and v and all(isinstance(g, dict) for g in v):
            return v
    return None


def grader_score(g):
    for k in ("score", "passed", "pass", "ok"):
        v = g.get(k)
        if isinstance(v, bool):
            return 1.0 if v else 0.0
        if isinstance(v, (int, float)):
            return float(v)
    return None


def rescore(run, excluded):
    """Score without excluded and with-only graders, or None if graders aren't listed."""
    graders = grader_list(run)
    if graders is None:
        return None
    total = weight_sum = 0.0
    for g in graders:
        name = str(g.get("name") or g.get("id") or "")
        if name in excluded or g.get("withOnly") or g.get("with_only"):
            continue
        s = grader_score(g)
        if s is None:
            return None
        w = g.get("weight", 1)
        w = float(w) if isinstance(w, (int, float)) and not isinstance(w, bool) else 1.0
        total += s * w
        weight_sum += w
    return total / weight_sum if weight_sum else None


def run_metrics(run, excluded, notes):
    score = run.get("score") if isinstance(run.get("score"), (int, float)) else None
    if excluded:
        s = rescore(run, excluded)
        if s is None:
            notes.add("grader 목록이 없어 형식 grader를 빼지 못함")
        else:
            score = s
    cost, _ = first_number(run, COST_KEYS)
    turns, _ = first_number(run, TURN_KEYS)
    tokens = None
    for k in USAGE_KEYS:
        tokens = usage_tokens(run.get(k))
        if tokens:
            break
    if tokens is None:
        tokens = usage_tokens(run)
    tools = None
    trace = next((run[k] for k in TRACE_KEYS if isinstance(run.get(k), str)), None)
    if trace and (tokens is None or turns is None or tools is None):
        t = from_trace(trace)
        if t is not None:
            tokens = tokens or t[0]
            turns = turns if turns is not None else float(t[1])
            tools = float(t[2])
            notes.add("토큰·턴·도구 호출은 trace에서 셈")
    return {
        "score": score,
        "tokens": sum(tokens) if tokens else None,
        "turns": turns,
        "tools": tools,
        "cost": cost,
    }


def cases_of(data):
    if isinstance(data, dict) and isinstance(data.get("cases"), list):
        for c in data["cases"]:
            if isinstance(c, dict) and isinstance(c.get("arms"), dict):
                yield str(c.get("name") or c.get("id") or "?"), c["arms"]


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def spread(xs):
    xs = [x for x in xs if x is not None]
    return max(xs) - min(xs) if len(xs) > 1 else 0.0


def fmt(v, kind):
    if v is None:
        return "—"
    if kind == "score":
        return f"{v:.2f}"
    if kind == "cost":
        return f"${v:.2f}"
    return f"{v:,.0f}"


def change(a, b):
    """Relative change from b (without) to a (with)."""
    if a is None or b is None or b == 0:
        return None
    return (a - b) / b


def pct(x):
    return "—" if x is None else f"{x * 100:+.0f}%"


def judge(d_score, noise, d_tokens, d_turns):
    """A hint by SPEC-003's starting values; the decision stays with the person (ADR 0009)."""
    if d_score is None:
        return "점수 없음"
    savings = [-x for x in (d_tokens, d_turns) if x is not None]
    best_saving = max(savings) if savings else None
    growth = d_tokens if d_tokens is not None else None
    if d_score >= KEEP_SCORE and d_score > noise:
        return "유지 후보 (점수)"
    if abs(d_score) < BORDER_SCORE and best_saving is not None and best_saving >= KEEP_SAVING:
        return "유지 후보 (토큰·턴)"
    if d_score >= BORDER_SCORE or (best_saving is not None and best_saving >= BORDER_SAVING):
        return "경계: 4회로 다시"
    if growth is not None and growth > SHRINK_GROWTH and d_score < BORDER_SCORE:
        return "축소 후보 (이득 없이 토큰 증가)"
    return "차이 없음"


def summarize(data, plugin, excluded):
    notes = set()
    rows, totals = [], {"with": [], "without": []}
    for name, arms in cases_of(data):
        for arm, runs in arms.items():
            runs = [r for r in runs if isinstance(r, dict)] if isinstance(runs, list) else []
            ms = [run_metrics(r, excluded, notes) for r in runs]
            row = {k: mean([m[k] for m in ms]) for k in ("score", "tokens", "turns", "tools", "cost")}
            row["noise"] = spread([m["score"] for m in ms])
            row["token_noise"] = change(max([m["tokens"] for m in ms if m["tokens"] is not None], default=None),
                                        min([m["tokens"] for m in ms if m["tokens"] is not None], default=None))
            rows.append((name, arm, len(runs), row))
            if arm in totals:
                totals[arm].append(row)
    out = [f"### {plugin or 'plugin'}: 켠 것과 끈 것 비교 (SPEC-003)", ""]
    if not rows:
        out.append("결과 파일에서 케이스를 찾지 못했어요.")
        return "\n".join(out) + "\n"
    out += ["| 케이스 | arm | 실행 | 점수 | 점수 흔들림 | 토큰 | 토큰 흔들림 | 턴 | 도구 호출 | 비용 |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    for name, arm, n, r in rows:
        out.append(f"| {name} | {arm} | {n} | {fmt(r['score'], 'score')} | {fmt(r['noise'], 'score')} | "
                   f"{fmt(r['tokens'], 'n')} | {pct(r['token_noise'])} | {fmt(r['turns'], 'n')} | "
                   f"{fmt(r['tools'], 'n')} | {fmt(r['cost'], 'cost')} |")
    w = {k: mean([r[k] for r in totals["with"]]) for k in ("score", "tokens", "turns", "cost")}
    wo = {k: mean([r[k] for r in totals["without"]]) for k in ("score", "tokens", "turns", "cost")}
    noise = max([r["noise"] for r in totals["with"] + totals["without"]], default=0.0)
    if w["score"] is not None and wo["score"] is not None:
        d_score = w["score"] - wo["score"]
        d_tokens, d_turns = change(w["tokens"], wo["tokens"]), change(w["turns"], wo["turns"])
        out += ["",
                f"- 점수: 켬 {w['score']:.2f}, 끔 {wo['score']:.2f}, 차이 {d_score:+.2f} (같은 arm 안 흔들림 최대 {noise:.2f})",
                f"- 토큰 {pct(d_tokens)}, 턴 {pct(d_turns)}, 비용 켬 {fmt(w['cost'], 'cost')} / 끔 {fmt(wo['cost'], 'cost')} (케이스 평균)",
                f"- 참고 판단: {judge(d_score, noise, d_tokens, d_turns)}. 결정은 ADR 0009에서 해요."]
    else:
        out += ["", "- with·without 두 arm이 모두 있어야 비교할 수 있어요."]
    if excluded and not any(n.startswith("grader 목록이 없어") for n in notes):
        out.append(f"- 점수에서 뺀 grader: {', '.join(sorted(excluded))}, with-only grader")
    for n in sorted(notes):
        out.append(f"- {n}")
    return "\n".join(out) + "\n"


def describe_fields(data):
    """Which keys the first run has, so the real layout can be read from the log."""
    for name, arms in cases_of(data):
        for arm, runs in arms.items():
            if isinstance(runs, list) and runs and isinstance(runs[0], dict):
                run = runs[0]
                parts = []
                for k, v in sorted(run.items()):
                    kind = type(v).__name__
                    if isinstance(v, dict):
                        kind = "dict(" + ", ".join(sorted(v)[:12]) + ")"
                    elif isinstance(v, list) and v and isinstance(v[0], dict):
                        kind = "list[dict(" + ", ".join(sorted(v[0])[:12]) + ")]"
                    parts.append(f"{k}: {kind}")
                return f"fields of {name}.{arm}[0]: " + "; ".join(parts)
    return "no run found"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("result")
    p.add_argument("--plugin", default="")
    p.add_argument("--exclude-grader", action="append", default=[])
    p.add_argument("--fields", action="store_true", help="also print the first run's fields to stderr")
    a = p.parse_args(argv)
    with open(a.result, encoding="utf-8") as f:
        data = json.load(f)
    if a.fields:
        print(describe_fields(data), file=sys.stderr)
    sys.stdout.write(summarize(data, a.plugin, set(a.exclude_grader)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
