"""Shared fixtures for the tdd-pipeline script tests. Not a test module itself."""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.normpath(os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, SCRIPTS)

import tddlib  # noqa: E402


def write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def read(root, rel=None):
    path = os.path.join(root, rel) if rel else root
    with open(path, encoding="utf-8") as f:
        return f.read()


def make_run(root, mode="locked", phase="design", run_id="r1", task=None):
    """A run folder as state.py start would leave it, without git."""
    run = os.path.join(root, ".tdd", run_id)
    os.makedirs(os.path.join(run, "logs"), exist_ok=True)
    front = {"mode": mode}
    front.update(task or {})
    tddlib.write_doc(os.path.join(run, "00-task.md"), front, "goal")
    tddlib.write_phase(run, phase)
    with open(os.path.join(root, ".tdd", "current"), "w") as f:
        f.write(run_id + "\n")
    return run


def run_script(name, args=(), root=None, stdin=None, env=None):
    """Run a script with python3 -I the way the hooks and the skill do."""
    e = dict(os.environ)
    e.pop("CLAUDE_PROJECT_DIR", None)
    if root:
        e["CLAUDE_PROJECT_DIR"] = root
    if env:
        e.update(env)
    data = stdin if isinstance(stdin, (str, type(None))) else json.dumps(stdin)
    return subprocess.run([sys.executable, "-I", os.path.join(SCRIPTS, name)] + list(args),
                          input=data, capture_output=True, text=True, env=e, cwd=root or None, timeout=120)
