"""用四个缩写句实际运行专项核查；整批历史预测另行复算。"""

from copy import deepcopy
from pathlib import Path
import sys
import unittest

HOME = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(HOME / "src"), str(HOME)]

from core import sha
from engine.report_checks import Evidence
from engine.report_edits import review, suggest
from engine.report_extensions import verify_page
from special import audit


def example(report, text):
    """核查器只接收句子与固定证据，不读标签或预测。这里的读回校验只覆盖表内字段。"""
    doc = next(r for r in audit.table("reports.csv") if r["report_id"] == report)
    inp = dict(report_id=report, ticker=doc["ticker"], company=doc["company"],
               page=int(doc["page"]), sources=doc["sources"].split("|"), as_of=doc["date"],
               text=text, text_sha256=sha(text), converted_enumeration=[], ocr=False)
    docs = audit.index(audit.table("filings.csv"), "source")
    snapshot = {}
    for f in audit.table("evidence.csv"):
        if f["source"] not in inp["sources"] or f["annotation_only"] == "1":
            continue
        filing = docs[f["source"]]
        cell = {k: v for k, v in f.items() if v}
        cell.update(ticker=filing["ticker"], issued=filing["date"], sha=filing["pdf_sha256"], url=filing["url"])
        snapshot[f["eid"]] = cell

    def readback(item):
        return item == snapshot.get(item["eid"])

    return inp, deepcopy(list(snapshot.values())), readback


def unit_example():
    return example("AP202511041775026475", "2025年前三季度实现归母净利润12.4元,同比-6.8%。")


class ReportCases(unittest.TestCase):
    def test_numerical_value(self):
        results = verify_page(*example("AP202511021773654295", "2025年Q3营收1120亿元,同比19%。"))
        self.assertEqual((results[0]["token"], results[0]["category"]), ("1120", "数值"))
        self.assertEqual(results[1]["status"], "一致")

    def test_cumulative_and_single_quarter(self):
        result = verify_page(*example("AP202410291640560019", "公司2024年三季度实现营收23.12亿元,yoy-11.6%。"))[0]
        self.assertEqual(result["category"], "期间")
        self.assertEqual(result["alternative"], "603063_24T-1-365")
        self.assertIsNone(result["preview"])

    def test_net_income_and_adjusted_income(self):
        amount, rate = verify_page(*example(
            "AP202410311640633365", "2024年前三季度,公司实现归母净利润6.24亿元,同比下滑13.80%。"))
        self.assertEqual(amount["status"], "一致")
        self.assertEqual((rate["status"], rate["category"]), ("冲突", "口径"))
        self.assertEqual((rate["eid"], rate["alternative"]), ("002372_24T-2-295", "002372_24T-2-418"))
        self.assertIsNone(rate["preview"])

    def test_review_does_not_overwrite(self):
        inp, facts, readback = unit_example()
        saved = deepcopy(inp)
        result = verify_page(inp, facts, readback)[0]
        self.assertEqual(result["category"], "单位")
        edit = result["preview"]
        self.assertEqual((edit["old"], edit["new"]), ("元", "亿元"))
        self.assertTrue(edit["review_only"] and edit["reversible"] and edit["checked"])
        self.assertEqual(inp, saved)
        idx = Evidence(inp, facts, readback)
        hint = suggest(inp, result, idx)
        self.assertIsNone(review(inp, result, dict(hint, new="万元"), idx))
        self.assertIsNone(suggest(dict(inp, text=inp["text"] + "改"), result, idx))

    def test_ocr_never_proposes_replacement(self):
        inp, facts, readback = unit_example()
        item = verify_page(dict(inp, ocr=True), facts, readback)[0]
        self.assertEqual(item["category"], "单位")
        self.assertIsNone(item["preview"])

    def test_bad_evidence_cannot_trigger_edit(self):
        inp, facts, readback = unit_example()
        for cell in facts:
            cell["value"] = "0"
        self.assertFalse(Evidence(inp, facts, readback).accepted)
        result = verify_page(inp, facts, readback)[0]
        self.assertEqual(result["status"], "待核")
        self.assertIsNone(result["preview"])

    def test_no_use_of_future_or_other_issuer(self):
        inp, facts, readback = unit_example()
        for override in (dict(as_of="2000-01-01"), dict(ticker="000000"), dict(sources=[])):
            with self.subTest(override=override):
                changed = dict(inp, **override)
                self.assertFalse(Evidence(changed, facts, readback).accepted)
                self.assertIsNone(verify_page(changed, facts, readback)[0]["preview"])

    def test_archive(self):
        results = audit.audit()
        self.assertEqual(results["全部"]["核查点"], 623)
        panel = results["新专项"]["流程"]
        self.assertEqual((panel["原流程"]["检出"], panel["增强复核"]["检出"]), (17, 31))
        self.assertEqual(panel["增强复核"]["正确项误报"], 3)
        self.assertEqual(results["新留出"]["流程"]["增强复核"]["正确项确认"], 152)


if __name__ == "__main__":
    unittest.main()
