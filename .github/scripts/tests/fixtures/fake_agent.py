#!/usr/bin/env python3
"""Stand-in for `claude` and `opencode` in test_review_talk.py: replays $FAKE_DIR/<name>.json and logs each call."""
import json
import os
import sys

name = os.path.basename(sys.argv[0])
base = os.environ["FAKE_DIR"]
prompt = sys.stdin.read()
log = os.path.join(base, "calls.jsonl")
done = 0
if os.path.exists(log):
    with open(log, encoding="utf-8") as f:
        done = sum(1 for line in f if json.loads(line)["name"] == name)
docs = os.path.join(".tdd", os.listdir(".tdd")[0]) if os.path.isdir(".tdd") else None
with open(log, "a", encoding="utf-8") as f:
    f.write(json.dumps({
        "name": name, "argv": sys.argv[1:], "prompt": prompt, "cwd": os.getcwd(),
        "docs": sorted(os.listdir(docs)) if docs else [],
        "stray": os.path.exists("stray.txt"),
        "secrets": sorted(k for k in os.environ if "TOKEN" in k or "SECRET" in k or "KEY" in k),
    }) + "\n")
with open(os.path.join(base, name + ".json"), encoding="utf-8") as f:
    step = json.load(f)[done]
if step.get("touch"):
    with open(step["touch"], "w", encoding="utf-8") as f:
        f.write("x")
if step.get("no_output"):
    print("boom", file=sys.stderr)
    sys.exit(1)
session = step.get("session", name + "-1")
usage = {"input": 10, "output": 5}


def out(ev):
    print(json.dumps(ev))


if name == "claude":
    out({"type": "system", "subtype": "init", "session_id": session})
    for i, command in enumerate(step.get("commands", [])):
        out({"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "t%d" % i, "name": "Bash", "input": {"command": command}}]}})
        out({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t%d" % i,
                                                      "content": step.get("outputs", ["x"] * 9)[i]}]}})
    out({"type": "result", "subtype": step.get("subtype", "success"), "is_error": step.get("is_error", False),
         "result": step.get("text", ""), "session_id": session, "total_cost_usd": step.get("cost", 0.1), "num_turns": 1,
         "permission_denials": step.get("denials", []),
         "modelUsage": {"m": {"inputTokens": usage["input"], "outputTokens": usage["output"]}}})
else:
    def ev(kind, message, **part):
        out({"type": kind, "sessionID": session, "part": dict(part, messageID=message, sessionID=session)})
    ev("step_start", "m1")
    ev("text", "m1", text="Let me look.")
    for tool, status in step.get("tools", [["read", "completed"]]):
        ev("tool_use", "m1", tool=tool, state={"status": status, "input": {"path": "a"}, "error": "Permission denied"})
    ev("step_finish", "m1", reason="tool-calls", cost=0, tokens=dict(usage, reasoning=1, cache={"read": 2, "write": 0}))
    ev("step_start", "m2")
    if step.get("text"):
        ev("text", "m2", text=step["text"])
    ev("step_finish", "m2", reason="stop", cost=0, tokens=dict(usage, reasoning=1, cache={"read": 2, "write": 0}))
    if step.get("is_error"):
        out({"type": "error", "sessionID": session, "error": {"type": "unknown", "message": "model gone"}})
sys.exit(step.get("rc", 0))
