#!/usr/bin/env python3
"""SubagentStop hook of the tdd-pipeline plugin. Python 3 standard library only.

Does nothing unless a run is active. Then, by agent:

- design-reviewer, code-reviewer, test-checker: these agents are read-only, so the hook saves the review they
  end with (front matter + short list) as 02-design-review.md, 06-code-review.md or 05-test-check.md.
- implementer, in locked and lean mode, in the implement phase: runs run_tests.py green. When the tests fail
  and fewer than 3 rounds have run, it answers {"decision": "block", "reason": ...} so the implementer goes on
  with the failure summary instead of stopping. In the fix phase (after code review) it records the result and
  never blocks.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_tests  # noqa: E402
import tddlib  # noqa: E402

REVIEW_DOCS = {"design-reviewer": ("02-design-review.md", "verdict"),
               "code-reviewer": ("06-code-review.md", "verdict"),
               "test-checker": ("05-test-check.md", "status")}
REASON_LIMIT = 3000


def last_message(data):
    msg = data.get("last_assistant_message")
    if isinstance(msg, str) and msg.strip():
        return msg
    path = data.get("agent_transcript_path")
    if not path:
        return ""
    text = ""
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                m = ev.get("message") if isinstance(ev, dict) else None
                if not isinstance(m, dict) or m.get("role") != "assistant":
                    continue
                content = m.get("content")
                if isinstance(content, str):
                    parts = [content]
                elif isinstance(content, list):
                    parts = [c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"]
                else:
                    parts = []
                joined = "".join(parts).strip()
                if joined:
                    text = joined
    except OSError:
        return ""
    return text


def save_review(run, role, message):
    name, key = REVIEW_DOCS[role]
    lines = [l.rstrip() for l in message.splitlines()]
    # The review is the last front matter block that opens with the verdict key; an earlier "---" can be a rule.
    starts = [i for i in range(len(lines) - 1)
              if lines[i].strip() == "---" and lines[i + 1].strip().startswith(key + ":")]
    text = "\n".join(l for l in lines[starts[-1]:] if l.strip() != "```") if starts else ""
    front, _body = tddlib.parse_front_matter(text)
    path = os.path.join(run, name)
    if front.get(key):
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.rstrip("\n") + "\n")
    else:
        # No front matter: keep the words, mark the verdict unknown so the skill asks the agent again or stops.
        tddlib.write_doc(path, {key: "unknown"}, message.strip()[:4000])


def implementer_stop(root, run):
    phase = tddlib.read_phase(run)
    if phase not in ("implement", "green", "fix"):
        return None
    rc, out = run_tests.green(root, run, int(os.environ.get("TDD_TEST_TIMEOUT", run_tests.DEFAULT_TIMEOUT)))
    if rc == 0 or phase == "fix" or rc == 2:
        return None
    if out.get("round", 0) >= tddlib.GREEN_ROUND_LIMIT:
        return None
    with open(os.path.join(run, "05-test-result.md"), encoding="utf-8") as f:
        result = f.read()
    doc = tddlib.rel_to_root(os.path.join(run, "05-test-result.md"), root)
    reason = ("The tests still fail (round %d of %d). Fix the source, not the tests; test files are locked. "
              "Read %s, change the code, and stop again when you think it passes. Result:\n\n%s"
              % (out.get("round", 0), tddlib.GREEN_ROUND_LIMIT, doc, result))
    return {"decision": "block", "reason": reason[:REASON_LIMIT]}


def main():
    data = tddlib.read_hook_input(sys.stdin)
    if not data:
        return 0
    root = tddlib.project_dir(data)
    run = tddlib.active_run(root)
    if run is None:
        return 0
    role = tddlib.role_of(data.get("agent_type"))
    if role in REVIEW_DOCS:
        save_review(run, role, last_message(data))
        return 0
    if role == "implementer" and tddlib.green_hook_enabled(tddlib.run_mode(run)):
        answer = implementer_stop(root, run)
        if answer:
            print(json.dumps(answer, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
