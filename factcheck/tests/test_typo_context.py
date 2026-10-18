"""错别字混淆字表、确定性规则与改判测试（无模型调用）。"""
from __future__ import annotations

import unittest

from yjcheck.typo_context import TYPO_CONFUSION_PAIRS, typo_confusion_clues
from yjcheck.text_review import _retag_common_typos, _typo_rules


class TypoClueTests(unittest.TestCase):
    def test_clue_for_present_wrong_form(self) -> None:
        clues = typo_confusion_clues("同比降福扩大。")
        self.assertTrue(clues)
        self.assertEqual(clues[0]["source"]["text"], "降福")
        self.assertEqual(clues[0]["correct_form"], "降幅")

    def test_empty_when_no_wrong_form(self) -> None:
        self.assertEqual(typo_confusion_clues("公司经营平稳，无异常。"), [])

    def test_offset_translates(self) -> None:
        clue, = typo_confusion_clues("前缀：降福扩大", offset=10)
        self.assertEqual(clue["source"]["start"], 10 + 3)

    def test_invalid_inputs_rejected(self) -> None:
        with self.assertRaises(ValueError):
            typo_confusion_clues(123)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            typo_confusion_clues("x", offset=-1)


class TypoRulesTest(unittest.TestCase):
    def test_deterministic_pairs_flag(self) -> None:
        out = _typo_rules("同比降福扩大。截止1月5日，银行板块PB为0.53倍。")
        types = [f["error_type"] for f in out]
        self.assertEqual(types, ["错别字", "错别字"])
        self.assertTrue(all(f["validation"] == "source_typo_requires_review" for f in out))

    def test_context_dependent_pairs_not_flagged(self) -> None:
        # 己/途径/能量 are context-dependent: no deterministic finding
        self.assertEqual(_typo_rules("公司自己经营。通过该途径拓展。盈利能量稳定。"), [])


class RetagTests(unittest.TestCase):
    def test_common_typo_retagged_from_term_misuse(self) -> None:
        err = {"error_type": "术语误用", "spans": [{"text": "盈利能量稳定"}]}
        out = _retag_common_typos([err])
        self.assertEqual(out[0]["error_type"], "错别字")
        self.assertEqual(out[0]["original_error_type"], "术语误用")

    def test_non_typo_term_misuse_kept(self) -> None:
        err = {"error_type": "术语误用", "spans": [{"text": "市值5.37亿元"}]}
        out = _retag_common_typos([err])
        self.assertEqual(out[0]["error_type"], "术语误用")


if __name__ == "__main__":
    unittest.main()
