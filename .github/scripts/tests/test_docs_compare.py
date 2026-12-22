#!/usr/bin/env python3
"""Unit tests for docs_compare.py. Standard library only: python3 -I this file.

No network and no Claude: runs are short made-up traces. The real documents are checked by
dev-docs-compare.yml (`docs_compare.py check`)."""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import docs_compare as d  # noqa: E402

QUESTIONS = {q["id"]: q for q in d.load_questions()}


def use(id_, tool, **inp):
    return json.dumps({"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": id_, "name": tool, "input": inp}]}})


def result(id_, text):
    return json.dumps({"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": id_, "content": [{"type": "text", "text": text}]}]}})


def end(text, cost=0.05, turns=3):
    return json.dumps({"type": "result", "subtype": "success", "result": text, "total_cost_usd": cost, "num_turns": turns,
                       "modelUsage": {"m": {"inputTokens": 1, "outputTokens": 2, "cacheReadInputTokens": 30,
                                            "cacheCreationInputTokens": 4}}})


class Questions(unittest.TestCase):
    def test_four_of_each_kind(self):
        kinds = [q["kind"] for q in QUESTIONS.values()]
        self.assertEqual({k: kinds.count(k) for k in d.KINDS}, {"name": 4, "english": 4, "korean": 4})

    def test_graders_accept_the_answer_and_reject_the_wrong_one(self):
        for q in QUESTIONS.values():
            with self.subTest(q["id"]):
                self.assertTrue(d.grade(q, q["good"])["correct"])
                self.assertFalse(d.grade(q, q["wrong"])["correct"])


class Grade(unittest.TestCase):
    Q = {"facts": ["NLE_X", "again"], "files": [r"route\.c"]}

    def test_markdown_labels_and_detail_above_the_answer_line(self):
        g = d.grade(self.Q, "Try again later.\n\n**답:** `-NLE_X`\n**출처:** lib/route.c")
        self.assertTrue(g["correct"])
        self.assertEqual(g["answer"], "`-NLE_X`")

    def test_right_fact_with_the_wrong_file_is_not_correct(self):
        g = d.grade(self.Q, "답: -NLE_X, again\n출처: socket.c")
        self.assertTrue(g["facts"])
        self.assertFalse(g["correct"])

    def test_memory_counts_only_without_documents(self):
        text = "답: -NLE_X, again\n출처: 기억 (route.c)"
        self.assertFalse(d.grade(self.Q, text)["correct"])
        self.assertTrue(d.grade(self.Q, text, "none")["correct"])

    def test_no_answer_line(self):
        self.assertFalse(d.grade(self.Q, "NLE_X again route.c", "none")["correct"])


class Trace(unittest.TestCase):
    Q = {"evidence": "is sent to user space via an ancillary data"}

    def test_squash_sees_through_roff(self):
        roff = "The\n.I nsid\nis sent to\n.\\\" a comment\n\\fBuser space\\fP via an ancillary data."
        self.assertIn(d.squash(self.Q["evidence"]), d.squash(roff))

    def test_calls_evidence_and_totals(self):
        t = d.read_trace([use("1", d.SEARCH_TOOL, query="a"), result("1", '{"results": [{"doc_id": "man:x.7#A"}]}'),
                          use("2", d.SEARCH_TOOL, query="b"),
                          result("2", '{"results": [{"doc_id": "man:x.7#A"}, {"doc_id": "man:y.7#B~2"}]}'),
                          use("3", "mcp__plugin_dev-docs_devdocs__get_doc", doc_id="man:y.7#B~2"),
                          result("3", "The nsid is sent to user space via an ancillary data."),
                          "not json", end("답: x")], self.Q)
        self.assertEqual((t["cost"], t["turns"], t["tokens"], t["end"]), (0.05, 3, 37, "success"))
        steps = d.search_steps(t["calls"], lambda i: i == "man:y.7#B~2")
        self.assertEqual(steps, {"searches": 2, "first_hit": False, "searches_to_hit": 2, "seen_at": 3})
        self.assertIn("get_doc(man:y.7#B~2)*", d.show_calls(t["calls"]))

    def test_web(self):
        self.assertTrue(d.used_web([{"tool": "Bash", "input": {"command": "curl -s https://example.com"}}]))
        self.assertFalse(d.used_web([{"tool": "Bash", "input": {"command": "grep -rn curling docs"}}]))


class Plan(unittest.TestCase):
    def test_sixty_runs(self):
        runs = list(d.plan(list(QUESTIONS.values()), 2, d.CONFIGS))
        self.assertEqual(len(runs), 60)
        self.assertEqual(sum(c == "none" for _, c, _ in runs), 12)

    def test_only_grep_is_told_where_the_documents_are(self):
        q = QUESTIONS["name-1"]
        grep, dev, none = (d.command(c, q, "/corpus") for c in ("grep", "devdocs", "none"))
        self.assertIn("/corpus/docs", " ".join(grep))
        self.assertNotIn("/corpus", " ".join(dev))
        self.assertIn("--plugin-dir", dev)
        self.assertNotIn("--plugin-dir", grep)
        self.assertEqual(none[none.index("--tools") + 1], "")
        self.assertEqual(len({c[2] for c in (grep, dev, none)}), 1)  # the same prompt


class Report(unittest.TestCase):
    def test_tables(self):
        rows = []
        for config, cost in (("devdocs", 0.04), ("grep", 0.08)):
            for repeat in (1, 2):
                rows.append({"question": "en-1", "kind": "english", "config": config, "repeat": repeat, "cost": cost,
                             "turns": 4, "tokens": 100, "correct": repeat == 1, "facts": True, "web": False,
                             "plugin_used": config == "devdocs", "first_hit": repeat == 1, "searches_to_hit": repeat})
        text = d.report(rows)
        self.assertIn("| devdocs | english | 2 | 1 | 2 | $0.040 | 4.0 | 100 |", text)
        self.assertIn("cost -50%, turns +0%", text)
        self.assertIn("| english | 2 | 2 | 1 | 1.5 | 0 |", text)
        self.assertIn("Total: 4 runs, $0.24", text)


if __name__ == "__main__":
    unittest.main()
