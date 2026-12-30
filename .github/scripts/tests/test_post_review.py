#!/usr/bin/env python3
"""Tests for post_review.py: reading the review out of the action's execution file, without Claude or GitHub."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "post_review.py")
spec = importlib.util.spec_from_file_location("post_review", SCRIPT)
post_review = importlib.util.module_from_spec(spec)
sys.modules["post_review"] = post_review
spec.loader.exec_module(post_review)

REVIEW = "## 자동 리뷰\n\n- **범위:** a..b\n- **문제:** 없음"


def call(ident, name, given):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": ident, "name": name, "input": given}]}}


def answer(ident, text, error=False):
    return {"type": "user", "message": {"content": [
        {"type": "tool_result", "tool_use_id": ident, "content": text, "is_error": error}]}}


def result(text, denials=()):
    return {"type": "result", "subtype": "success", "is_error": False, "result": text,
            "permission_denials": list(denials)}


def diff_of(*paths):
    return "".join("diff --git a/%s b/%s\n@@ -1 +1 @@\n-x\n+y\n" % (p, p) for p in paths)


class ReviewText(unittest.TestCase):
    def test_takes_the_last_message_from_the_heading_on(self):
        text = post_review.review_text([result("테스트를 돌렸어요.\n\n" + REVIEW)])
        self.assertEqual(text, REVIEW)

    def test_words_after_the_heading_are_kept(self):
        text = REVIEW.replace("리뷰\n", "리뷰 (PR #7)\n", 1)
        self.assertEqual(post_review.review_text([result(text)]), text)

    def test_no_heading_is_no_review(self):
        self.assertIsNone(post_review.review_text([result("I could not post the comment.")]))

    def test_heading_must_start_a_line(self):
        self.assertIsNone(post_review.review_text([result("마지막에 `## 자동 리뷰`를 적어야 해요.")]))

    def test_no_result_message_is_no_review(self):
        self.assertIsNone(post_review.review_text([call("1", "Read", {"file_path": "/w/a.py"})]))

    def test_heading_alone_is_no_review(self):
        self.assertIsNone(post_review.review_text([result("## 자동 리뷰\n")]))


class Unopened(unittest.TestCase):
    FILES = ["a.py", "docs/b.md", "tests/a.py"]

    def test_a_diff_that_shows_every_file(self):
        seen = [call("1", "Bash", {"command": "git diff a..b"}), answer("1", diff_of(*self.FILES))]
        self.assertEqual(post_review.unopened(seen, self.FILES, "/w"), [])

    def test_stat_does_not_count_as_opening(self):
        seen = [call("1", "Bash", {"command": "git diff --stat a..b"}), answer("1", " a.py | 2 +-\n docs/b.md | 9 +")]
        self.assertEqual(post_review.unopened(seen, self.FILES, "/w"), self.FILES)

    def test_a_cut_diff_leaves_the_rest_unopened(self):
        seen = [call("1", "Bash", {"command": "git diff a..b"}), answer("1", diff_of("a.py"))]
        self.assertEqual(post_review.unopened(seen, self.FILES, "/w"), ["docs/b.md", "tests/a.py"])

    def test_read_counts_with_a_full_or_a_relative_path(self):
        seen = [call("1", "Read", {"file_path": "/w/docs/b.md"}), answer("1", "text"),
                call("2", "Read", {"file_path": "a.py"}), answer("2", "text")]
        self.assertEqual(post_review.unopened(seen, self.FILES, "/w"), ["tests/a.py"])

    def test_a_failed_read_does_not_count(self):
        seen = [call("1", "Read", {"file_path": "/w/a.py"}), answer("1", "too large", error=True)]
        self.assertIn("a.py", post_review.unopened(seen, self.FILES, "/w"))

    def test_a_result_in_blocks(self):
        seen = [call("1", "Bash", {"command": "git diff a..b"}),
                answer("1", [{"type": "text", "text": diff_of("a.py", "docs/b.md")}])]
        self.assertEqual(post_review.unopened(seen, self.FILES, "/w"), ["tests/a.py"])

    def test_printing_a_file_counts_and_running_it_does_not(self):
        seen = [call("1", "Bash", {"command": "sed -n 1,80p tests/a.py && python3 -I a.py"}), answer("1", "text")]
        self.assertEqual(post_review.unopened(seen, self.FILES, "/w"), ["a.py", "docs/b.md"])

    def test_a_long_diff_read_back_from_a_saved_file(self):
        seen = [call("1", "Read", {"file_path": "/tmp/out.txt"}), answer("1", "    12\tdiff --git a/a.py b/a.py")]
        self.assertEqual(post_review.unopened(seen, self.FILES, "/w"), ["docs/b.md", "tests/a.py"])


class Body(unittest.TestCase):
    def test_says_all_files_were_opened(self):
        body = post_review.body(REVIEW, ["a", "b"], [])
        self.assertTrue(body.startswith("## 자동 리뷰"))
        self.assertIn("바뀐 파일 2개를 모두 열었어요", body)
        self.assertTrue(body.endswith(post_review.FOOTER))

    def test_names_the_files_that_were_not_opened(self):
        body = post_review.body(REVIEW, ["a", "b", "c"], ["b", "c"])
        self.assertIn("3개 가운데 2개는 열지 않았어요", body)
        self.assertIn("`b`, `c`", body)

    def test_a_long_list_is_cut_with_a_count(self):
        files = ["f%02d" % n for n in range(30)]
        body = post_review.body(REVIEW, files, files)
        self.assertIn("`f09` 외 20개", body)
        self.assertNotIn("`f10`", body)

    def test_the_footer_is_not_doubled(self):
        self.assertEqual(post_review.body(REVIEW + "\n\n" + post_review.FOOTER, ["a"], []).count(post_review.FOOTER), 1)


class Main(unittest.TestCase):
    def run_main(self, messages, *extra):
        posted = []
        with tempfile.TemporaryDirectory() as d:
            run, files = os.path.join(d, "run.json"), os.path.join(d, "files.txt")
            with open(run, "w", encoding="utf-8") as f:
                f.write(messages if isinstance(messages, str) else json.dumps(messages, ensure_ascii=False))
            with open(files, "w", encoding="utf-8") as f:
                f.write("a.py\n")
            code = post_review.main(["--execution-file", run, "--files", files, *extra],
                                    post=lambda pr, body: posted.append((pr, body)))
        return code, posted

    def test_posts_the_review(self):
        code, posted = self.run_main([result(REVIEW)], "--pr", "7")
        self.assertEqual(code, 0)
        self.assertEqual(posted[0][0], "7")

    def test_fails_and_posts_nothing_without_a_review(self):
        denial = {"tool_name": "Bash", "tool_use_id": "1", "tool_input": {"command": "rm -rf build"}}
        code, posted = self.run_main([result("done", [denial])], "--pr", "7")
        self.assertEqual((code, posted), (1, []))

    def test_a_measurement_posts_nothing(self):
        self.assertEqual(self.run_main([result(REVIEW)]), (0, []))

    def test_a_broken_file_fails(self):
        self.assertEqual(self.run_main("{not json", "--pr", "7"), (1, []))


if __name__ == "__main__":
    unittest.main()
