#!/usr/bin/env python3
"""Show what Claude answered in runs that scored below 1, from `claude plugin eval` results.

Reads aggregate-result.json (written to --output-dir). Its layout is not documented, so this walks
it: an object with a numeric "score" below 1 that holds no scored children is a failing run. For each,
string fields longer than 20 characters are printed (cut to 1500), so the answer a regex grader
missed shows up in the CI log.
"""
import json
import sys

LIMIT = 1500
MAX_RUNS = 4


def leaves(node, path, depth=0):
    if depth > 6:
        return
    if isinstance(node, dict):
        for key, value in node.items():
            yield from leaves(value, f"{path}.{key}", depth + 1)
    elif isinstance(node, list):
        for i, value in enumerate(node[:50]):
            yield from leaves(value, f"{path}[{i}]", depth + 1)
    elif isinstance(node, str) and len(node) > 20:
        yield path, node


def has_scored_child(node):
    for value in node.values():
        items = value if isinstance(value, list) else [value]
        if any(isinstance(x, dict) and isinstance(x.get("score"), (int, float)) for x in items):
            return True
    return False


def failing(node, path="$"):
    # Known layout: cases[i].arms.<arm>[j] is one run with its score.
    if path == "$" and isinstance(node, dict) and isinstance(node.get("cases"), list):
        found = False
        for i, case in enumerate(node["cases"]):
            arms = case.get("arms") if isinstance(case, dict) else None
            if not isinstance(arms, dict):
                continue
            for arm, run_list in arms.items():
                for j, run in enumerate(run_list if isinstance(run_list, list) else []):
                    score = run.get("score") if isinstance(run, dict) else None
                    if isinstance(score, (int, float)) and score < 1:
                        found = True
                        yield f"$.cases[{i}]({case.get('name') or case.get('id') or ''}).arms.{arm}[{j}]", run
        if found:
            return
    yield from _failing(node, path)


def _failing(node, path="$"):
    if isinstance(node, dict):
        score = node.get("score")
        if isinstance(score, (int, float)) and score < 1 and not has_scored_child(node) \
                and "aggregate" not in path:
            yield path, node
            return
        for key, value in node.items():
            yield from _failing(value, f"{path}.{key}")
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from _failing(value, f"{path}[{i}]")


def show_trace(path: str, tail: int = 12) -> None:
    """Last text fields of a run's trace.jsonl (needs --keep-temp, or the file is gone)."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
    except OSError as e:
        print(f"(trace not readable: {e})")
        return
    found = []
    for n, line in enumerate(lines):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        kind = event.get("type", "?") if isinstance(event, dict) else "?"
        for sub, value in leaves(event, f"trace[{n}]({kind})"):
            found.append((sub, value))
    print(f"trace: {len(lines)} lines, last {min(tail, len(found))} text fields:")
    for sub, value in found[-tail:]:
        text = value if len(value) <= LIMIT else value[:LIMIT] + " ..."
        print(f"{sub}:\n{text}\n")


def main() -> int:
    with open(sys.argv[1], encoding="utf-8") as f:
        data = json.load(f)
    runs = list(failing(data))
    for path, node in runs[:MAX_RUNS]:
        print(f"--- {path} (score {node.get('score')}); keys: {', '.join(sorted(node))}")
        for sub, value in leaves(node, path):
            if sub.endswith(".tracePath"):
                continue
            text = value if len(value) <= LIMIT else value[:LIMIT] + " ..."
            print(f"{sub}:\n{text}\n")
        trace = node.get("tracePath")
        if isinstance(trace, str):
            show_trace(trace)
    if not runs:
        print("no failing run found")
    return 0


if __name__ == "__main__":
    sys.exit(main())
