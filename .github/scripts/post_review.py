#!/usr/bin/env python3
"""Post Claude's PR review as one comment, and fail the job when there is no review (SPEC-002).

claude-review.yml runs this after the Claude step. Claude's last message is the review; this script posts it, so
a refused comment call can no longer end in a green run without a comment. It also counts, from what the tools
returned, which changed files the review opened, instead of relying on what the review says it read.

    post_review.py --execution-file claude-execution-output.json --files changed.txt [--pr 12]

Without --pr nothing is posted (a measurement): the review and the commands behind it go to the log only.
"""
import argparse
import json
import os
import re
import subprocess
import sys

HEADING = "## 자동 리뷰"
FOOTER = "🤖 Generated with [Claude Code](https://claude.com/claude-code)"
SHOWN = 10  # unopened files named in the comment
DIFF_HEADER = re.compile(r'diff --git "?a/.*? "?b/([^"\n]+)"?')
PRINTS_FILE = r"(?:\b(?:cat|nl|sed|head|tail)\b|\bgit show\b)[^|;&\n]*"


def blocks(message):
    content = (message.get("message") or {}).get("content")
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def text_of(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text", "") for b in content or [] if isinstance(b, dict))


def result_of(messages):
    return next((m for m in reversed(messages) if m.get("type") == "result"), {})


def review_text(messages):
    """The last message from the heading on, or None when it holds no review."""
    m = re.search(r"^%s\b.*\n(?=[\s\S]*\S)[\s\S]*" % re.escape(HEADING), result_of(messages).get("result") or "", re.M)
    return m.group(0).strip() if m else None


def unopened(messages, files, root):
    """The changed files whose diff or text no tool call returned, in the order given."""
    calls, seen = {}, set()
    for message in messages:
        for b in blocks(message):
            if b.get("type") == "tool_use":
                calls[b.get("id")] = (b.get("name"), b.get("input") or {})
            elif b.get("type") == "tool_result" and not b.get("is_error"):
                name, given = calls.get(b.get("tool_use_id"), (None, {}))
                seen.update(DIFF_HEADER.findall(text_of(b.get("content"))))
                if name == "Read":
                    seen.add(os.path.relpath(os.path.join(root, given.get("file_path", "")), root))
                elif name == "Bash":
                    command = given.get("command", "")
                    seen.update(f for f in files if re.search(PRINTS_FILE + r"(?<![\w./-])%s(?![\w./-])" % re.escape(f),
                                                             command))
    return [f for f in files if f not in seen]


def body(review, files, left):
    if left:
        names = ", ".join("`%s`" % f for f in left[:SHOWN])
        more = " 외 %d개" % (len(left) - SHOWN) if len(left) > SHOWN else ""
        note = "바뀐 파일 %d개 가운데 %d개는 열지 않았어요: %s%s" % (len(files), len(left), names, more)
    else:
        note = "바뀐 파일 %d개를 모두 열었어요." % len(files)
    review = review.replace(FOOTER, "").rstrip()
    return "%s\n\n_실행 기록으로 센 것: %s_\n\n%s" % (review, note, FOOTER)


def refused(messages):
    """One line per refused tool call. Claude ends normally after one, so the log has to name it."""
    for d in result_of(messages).get("permission_denials") or []:
        given = json.dumps(d.get("tool_input"), ensure_ascii=False)
        yield "%s %s" % (d.get("tool_name"), given[:300])


def commands(messages):
    """What the review ran, so that a measurement can be checked for looking at the later fixes."""
    for message in messages:
        for b in blocks(message):
            if b.get("type") == "tool_use":
                yield "%s %s" % (b.get("name"), json.dumps(b.get("input"), ensure_ascii=False)[:300])


def gh_comment(pr, text):
    subprocess.run(["gh", "pr", "comment", pr, "--body-file", "-"], input=text, text=True, encoding="utf-8", check=True)


def main(argv=None, post=gh_comment):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--execution-file", required=True)
    p.add_argument("--files", required=True, help="the changed files, one per line")
    p.add_argument("--pr", help="the pull request to comment on")
    args = p.parse_args(argv)
    try:
        with open(args.execution_file, encoding="utf-8") as f:
            messages = json.load(f)
        with open(args.files, encoding="utf-8") as f:
            files = f.read().splitlines()
    except (OSError, ValueError) as e:
        print("::error::cannot read the review run: %s" % e)
        return 1
    for line in refused(messages):
        print("refused call: %s" % line)
    review = review_text(messages)
    if review is None:
        print("::error::Claude ended without a review, so nothing was posted. This run does not mean the PR is fine.")
        return 1
    text = body(review, files, unopened(messages, files, os.getcwd()))
    print("\n".join("| " + line for line in text.splitlines()))  # a line that starts with :: would be a command
    if args.pr:
        post(args.pr, text)
    else:
        for line in commands(messages):
            print("ran: %s" % line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
