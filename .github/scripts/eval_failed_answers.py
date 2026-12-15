#!/usr/bin/env python3
"""Print Claude's answers from runs that scored below 1 in a `claude plugin eval --json` result.

The JSON layout is not documented, so this walks it: any object with a numeric "score" below 1
is a failing run or case, and string fields under it whose key mentions message, response,
answer or output are printed (cut to 1500 characters each).
"""
import json
import sys

KEYS = ("message", "response", "answer", "output", "text")
LIMIT = 1500


def strings(node, path):
    if isinstance(node, dict):
        for key, value in node.items():
            sub = f"{path}.{key}"
            if isinstance(value, str) and any(k in key.lower() for k in KEYS) and len(value) > 20:
                yield sub, value
            elif isinstance(value, (dict, list)):
                yield from strings(value, sub)
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from strings(value, f"{path}[{i}]")


def failing(node, path="$"):
    if isinstance(node, dict):
        score = node.get("score")
        if isinstance(score, (int, float)) and score < 1 and not any(
                isinstance(v, list) and any(isinstance(x, dict) and "score" in x for x in v)
                for v in node.values()):
            yield path, node
            return
        for key, value in node.items():
            yield from failing(value, f"{path}.{key}")
    elif isinstance(node, list):
        for i, value in enumerate(node):
            yield from failing(value, f"{path}[{i}]")


def main() -> int:
    with open(sys.argv[1], encoding="utf-8") as f:
        data = json.load(f)
    shown = 0
    for path, node in failing(data):
        name = node.get("case") or node.get("name") or node.get("id") or path
        print(f"--- {name} (score {node.get('score')})")
        for sub, value in strings(node, path):
            text = value if len(value) <= LIMIT else value[:LIMIT] + " ..."
            print(f"{sub}:\n{text}\n")
            shown += 1
    if not shown:
        print("no answer text found in the failing runs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
