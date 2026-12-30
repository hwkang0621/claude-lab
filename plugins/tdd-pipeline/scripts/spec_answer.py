#!/usr/bin/env python3
"""PostToolUse hook of the tdd-pipeline plugin on AskUserQuestion: record that the user confirmed the spec.
Python 3 standard library only.

Does nothing unless a run waits for a confirmation (see spec_confirm.py). The spec counts as confirmed only when

- the question carries the code that `spec_confirm.py show` printed for the text as it is now, and
- the answer is `Confirm` or `확인`, with nothing added but a "(Recommended)" mark.

Any other answer, words the user typed, a dismissed question and one that timed out leave the run waiting.
In `claude -p` there is no question to answer, so an unattended run cannot confirm anything.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spec_confirm  # noqa: E402
import tddlib  # noqa: E402

YES = re.compile(r"\s*(?:confirm|확인)\s*(?:\((?:recommended|추천|권장)\))?\s*", re.I)


def main():
    data = tddlib.read_hook_input(sys.stdin)
    response = data.get("tool_response")
    if not isinstance(response, dict) or not isinstance(response.get("answers"), dict):
        return 0
    if response.get("afkTimeoutMs"):
        return 0  # Claude Code went on by itself after askUserQuestionTimeout; nobody answered
    root = tddlib.project_dir(data)
    run = tddlib.active_run(root)
    if run is None or not spec_confirm.enabled(run):
        return 0
    text = spec_confirm.changes(root, run)
    if text and any(spec_confirm.code(text) in question and YES.fullmatch(str(answer))
                    for question, answer in response["answers"].items()):
        spec_confirm.agree(root, run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
