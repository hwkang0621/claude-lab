#!/usr/bin/env python3
"""Unit tests for eval_ablation_summary.py. Standard library only: python3 -I this file."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import eval_ablation_summary as s  # noqa: E402


def run(score, cost=None, turns=None, usage=None, graders=None, trace=None):
    r = {"score": score}
    if cost is not None:
        r["costUsd"] = cost
    if turns is not None:
        r["numTurns"] = turns
    if usage is not None:
        r["usage"] = usage
    if graders is not None:
        r["graders"] = graders
    if trace is not None:
        r["tracePath"] = trace
    return r


def g(name, passed, with_only=False):
    d = {"name": name, "passed": passed, "weight": 1}
    if with_only:
        d["withOnly"] = True
    return d


class Summary(unittest.TestCase):
    def test_table_and_delta_from_run_fields(self):
        data = {"cases": [{"name": "leak", "arms": {
            "with": [run(1.0, 0.05, 4, {"input_tokens": 900, "output_tokens": 100}),
                     run(1.0, 0.04, 4, {"input_tokens": 900, "output_tokens": 100})],
            "without": [run(0.5, 0.05, 6, {"input_tokens": 1800, "output_tokens": 200}),
                        run(0.5, 0.05, 6, {"input_tokens": 1800, "output_tokens": 200})]}}]}
        md = s.summarize(data, "demo", set())
        self.assertIn("| leak | with | 2 | 1.00 | 0.00 | 1,000 |", md)
        self.assertIn("| leak | without | 2 | 0.50 |", md)
        self.assertIn("차이 +0.50", md)
        self.assertIn("토큰 -50%", md)
        self.assertIn("턴 -33%", md)
        self.assertIn("유지 후보 (점수)", md)

    def test_excluded_format_grader_and_with_only(self):
        with_graders = [g("socket-leak", True), g("verdict", True), g("skill-fired", True, with_only=True)]
        without_graders = [g("socket-leak", True), g("verdict", False)]
        data = {"cases": [{"name": "leak", "arms": {
            "with": [run(1.0, graders=with_graders)],
            "without": [run(0.5, graders=without_graders)]}}]}
        md = s.summarize(data, "demo", {"verdict"})
        self.assertIn("차이 +0.00", md)
        self.assertIn("점수에서 뺀 grader: verdict", md)
        self.assertIn("차이 없음", md)

    def test_note_when_graders_are_not_listed(self):
        data = {"cases": [{"name": "x", "arms": {"with": [run(1.0)], "without": [run(0.75)]}}]}
        md = s.summarize(data, "demo", {"verdict"})
        self.assertIn("grader 목록이 없어", md)
        self.assertNotIn("점수에서 뺀 grader", md)
        self.assertIn("차이 +0.25", md)

    def test_tokens_turns_tools_from_trace(self):
        lines = [
            {"type": "assistant", "message": {"id": "m1", "usage": {"input_tokens": 10, "output_tokens": 1},
                                              "content": [{"type": "text", "text": "a"}]}},
            {"type": "assistant", "message": {"id": "m1", "usage": {"input_tokens": 100, "output_tokens": 20,
                                                                    "cache_read_input_tokens": 30},
                                              "content": [{"type": "tool_use", "id": "t1"}]}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1"}]}},
            {"type": "assistant", "message": {"id": "m2", "usage": {"input_tokens": 200, "output_tokens": 50},
                                              "content": [{"type": "tool_use", "id": "t2"}]}},
            "not json",
        ]
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False, encoding="utf-8") as f:
            for ln in lines:
                f.write((ln if isinstance(ln, str) else json.dumps(ln)) + "\n")
            path = f.name
        try:
            tokens, turns, tools = s.from_trace(path)
            self.assertEqual(tokens, (330, 70))
            self.assertEqual(turns, 2)
            self.assertEqual(tools, 2)
            notes = set()
            m = s.run_metrics(run(1.0, trace=path), set(), notes)
            self.assertEqual(m["tokens"], 400)
            self.assertEqual(m["turns"], 2)
            self.assertIn("토큰·턴·도구 호출은 trace에서 셈", notes)
        finally:
            os.unlink(path)

    def test_missing_trace_and_fields_show_dash(self):
        data = {"cases": [{"name": "x", "arms": {"with": [run(1.0, trace="/nonexistent/trace.jsonl")],
                                                "without": [run(1.0)]}}]}
        md = s.summarize(data, "demo", set())
        self.assertIn("| x | with | 1 | 1.00 | 0.00 | — | — | — | — | — |", md)

    def test_no_cases(self):
        self.assertIn("케이스를 찾지 못했어요", s.summarize({}, "demo", set()))


class Judge(unittest.TestCase):
    def test_token_saving_keeps(self):
        self.assertEqual(s.judge(0.0, 0.0, -0.20, None), "유지 후보 (토큰·턴)")

    def test_border(self):
        self.assertEqual(s.judge(0.07, 0.0, None, None), "경계: 4회로 다시")
        self.assertEqual(s.judge(0.0, 0.0, -0.12, None), "경계: 4회로 다시")

    def test_growth_shrinks(self):
        self.assertEqual(s.judge(0.0, 0.0, 0.30, 0.10), "축소 후보 (이득 없이 토큰 증가)")

    def test_score_gain_inside_noise_is_not_keep(self):
        self.assertEqual(s.judge(0.25, 0.25, None, None), "경계: 4회로 다시")


class Cli(unittest.TestCase):
    def test_main_prints_markdown_and_fields(self):
        data = {"cases": [{"name": "x", "arms": {"with": [run(1.0, 0.02)], "without": [run(1.0, 0.03)]}}]}
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as f:
            json.dump(data, f)
            path = f.name
        try:
            buf, err = io.StringIO(), io.StringIO()
            old = sys.stderr
            sys.stderr = err
            try:
                with redirect_stdout(buf):
                    self.assertEqual(s.main([path, "--plugin", "demo", "--fields"]), 0)
            finally:
                sys.stderr = old
            self.assertIn("### demo", buf.getvalue())
            self.assertIn("fields of x.with[0]: costUsd: float; score: float", err.getvalue())
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
