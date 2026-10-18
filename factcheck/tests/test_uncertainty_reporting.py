"""Opt-in sampling orchestration tests (no model calls, no gold)."""
from __future__ import annotations

import unittest

from yjcheck.uncertainty_reporting import detect_text_sampled


def _chat_with_errors(present_until: int):
    """A fake budgeted chat that reports one candidate for the first N calls."""
    calls = {"n": 0}

    def chat(messages, *, purpose):
        calls["n"] += 1
        if calls["n"] <= present_until:
            return {"content": '{"errors": [{"error_type": "冗余语句", "spans": [{"start": 0, "end": 4, "text": "这是一段"}], "reason": "测试重复"}]}', "trace": {}}
        return {"content": '{"errors": []}', "trace": {}}

    return chat


class DetectTextSampledTest(unittest.TestCase):
    def test_trials_one_is_unchanged_single_run(self) -> None:
        report = detect_text_sampled(
            "这是一段话", document_id="d", detector="model_direct",
            chat=_chat_with_errors(3), trials=1)
        self.assertNotIn("consensus", report)
        self.assertNotIn("confidence", report["errors"][0])

    def test_trials_three_merges_and_attaches_interval(self) -> None:
        report = detect_text_sampled(
            "这是一段话", document_id="d", detector="model_direct",
            chat=_chat_with_errors(3), trials=3)
        self.assertEqual(report["consensus"]["runs"], 3)
        candidate = report["errors"][0]
        self.assertEqual(candidate["confidence"]["votes"], 3)
        self.assertEqual(candidate["confidence"]["trials"], 3)
        self.assertIn("decision_band", candidate)

    def test_absent_runs_are_not_counted(self) -> None:
        report = detect_text_sampled(
            "这是一段话", document_id="d", detector="model_direct",
            chat=_chat_with_errors(2), trials=3)
        candidate = report["errors"][0]
        self.assertEqual(candidate["confidence"]["votes"], 2)
        self.assertEqual(candidate["confidence"]["trials"], 3)

    def test_without_chat_single_pass_with_note(self) -> None:
        report = detect_text_sampled(
            "这是一段话", document_id="d", detector="model_direct",
            chat=None, trials=3)
        self.assertEqual(report["consensus"]["runs"], 1)

    def test_invalid_trials_rejected(self) -> None:
        with self.assertRaises(ValueError):
            detect_text_sampled("x", document_id="d", trials=0)


if __name__ == "__main__":
    unittest.main()
