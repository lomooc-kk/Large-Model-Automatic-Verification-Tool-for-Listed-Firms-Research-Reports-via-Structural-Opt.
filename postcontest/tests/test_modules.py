"""运行路径和评测隔离。固定输入不调用远端模型、不改写账本。"""

import json
import sys
import unittest

from unittest.mock import patch
from core import READY, WAIT, NO, YES, rows, sha
from detect import detect
from engine import notice, signals
from engine.messages import packed, focused
from engine.windows import plan
from engine.passages import extract_scoped, restore_copy
from evidence import Index
from paper import analyze
from repair import suggest
from recheck import recheck
from route import accept


def document(text):
    return dict(doc_id="test", scene="个股研报", content=text, content_sha256=sha(text))


def claims(text):
    return extract_scoped(
        dict(
            report_id="unit",
            ticker="600036",
            company="招商银行",
            text=text,
            as_of="2026-04-29",
            url="local",
            page=1,
            page_offset=0,
            pdf_sha256=sha(text),
        )
    )


class PaperTests(unittest.TestCase):
    def test_coverage_and_global_coordinates(self):
        tail = "末段仅出现的独立标记"
        doc = document(('已有信息“原文”与"披露"。📄还有下一段。\n' * 800) + tail + "。")
        spans = plan(doc)
        self.assertGreater(len(spans), 1)
        self.assertEqual((spans[0].start, spans[-1].end), (0, len(doc["content"])))
        for i, w in enumerate(spans):
            self.assertLessEqual(len(packed(focused(w.doc(doc, i))).encode()), 30000)
            self.assertFalse(w.hard_cut)
            if i:
                self.assertLessEqual(w.start, spans[i - 1].end)
                self.assertGreater(w.end, spans[i - 1].end)
        calls = []

        def get(model, phase, did, query, cap):
            calls.append(did)
            text = json.loads(query[1]["content"])["原文"]
            return dict(
                seq=len(calls),
                status="ok",
                response=packed(dict(errors=[[6, tail]] if tail in text else [])),
            )

        result = analyze(doc, "glm", get)
        self.assertFalse(result["needs_review"])
        self.assertEqual(len(calls), len(spans))
        points = [f["anchors"][0] for f in result["main"] if f["source"] == "model"]
        self.assertEqual(
            points, [dict(start=doc["content"].index(tail), end=len(doc["content"]) - 1, text=tail)]
        )
        self.assertFalse(
            any(
                x.startswith(("evals.", "bench.")) or x in {"evaluate", "paper_score", "dataset"}
                for x in sys.modules
            )
        )

    def test_incomplete_and_hard_cut(self):
        doc = document("甲" * 12000)

        def get(model, phase, did, *args):
            return None if did.endswith("-w1") else dict(seq=2, status="ok", response='{"errors":[]}')

        result = analyze(doc, "glm", get)
        self.assertTrue(result["windows"][0]["hard_cut"])
        self.assertEqual(result["final_status"], "incomplete")
        self.assertTrue(result["needs_review"])
        full = analyze(doc, "ds", lambda *a: dict(seq=1, status="ok", response='{"errors":[]}'))
        self.assertTrue(full["needs_review"])
        self.assertEqual(full["final_status"], "ok")

    def test_rules_are_not_model_completion(self):
        doc = document("营业收入为亿元。主要存放于主要存放于银行。")
        result = analyze(doc, "ds", lambda *a: None)
        self.assertTrue(result["needs_review"])
        self.assertEqual(result["status"], "missing")
        self.assertTrue({"数值缺失", "冗余语句"} <= {r["error_type"] for r in result["main"]})

    def test_text_pairs(self):
        for typ, original, corrected in (
            ("时间信息非法", "2026年9月21日（星期五）", "2026年9月21日（星期一）"),
            ("术语误用", "市净率（PE）", "市净率（pb）"),
            ("金融要素缺失", "多类客户，例如。", "多类客户，例如高校。"),
            ("金融要素缺失", "形成“生产+服务+”组合。", "形成“生产+服务”组合。"),
            ("金融要素缺失", "均价200元/吨，，均有上涨。", "均价200元/吨，较上年上涨。"),
            ("数值缺失", "归母净利润约为 亿元，", "归母净利润约为 2 亿元，"),
            ("冗余语句", "主要存放于主要存放于银行", "主要存放于银行"),
        ):
            self.assertEqual([s["error_type"] for s in signals.cues(original)], [typ])
            self.assertEqual(list(signals.cues(corrected)), [])


class PassageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 测试专用表格夹具。独立命令 blocks 复核 PDF 原页。
        cls.index = Index(rows(READY / "disclosures.jsonl"), verify=lambda fact: True)

    def test_period_scope_and_comparison(self):
        sample = claims(
            "2026年一季度营收869.4亿元，较2025年全年增速提升，归母净利润37.8亿元。预计，2026年一季度归母净利润1亿元。2025年全年营收1亿元。"
        )
        self.assertEqual([x["period"] for x in sample], ["2026Q1", "2026Q1", "2026Q1", "2025FY"])
        self.assertEqual([detect(x, self.index)["status"] for x in sample[:3]], [YES, NO, WAIT])
        for part in [
            "2026Q1海外业务收入1亿元",
            "2026Q1母公司营业收入1亿元",
            "2026Q2营收1亿元",
            "2026Q1披露\n\n归母净利润1亿元",
            "2026Q1和2025Q1营收1亿元",
            "2026Q1营收1亿元，同比下降-1.2%",
        ]:
            c = claims(part)[-1]
            d = detect(c, self.index)
            self.assertEqual(d["status"], WAIT, part)
            self.assertFalse(suggest(c, d, self.index)["target"])

    def test_restore_raw_without_touching_rest(self):
        raw = " 2026 年一季度\n归母净利润 37.8 亿元，仍待确认。"
        (c,) = claims(raw)
        d = detect(c, self.index)
        self.assertEqual(d["status"], NO)
        saved = dict(d)
        p = suggest(c, d, self.index)
        self.assertTrue(recheck(c, p, self.index)["verified"])
        self.assertEqual(restore_copy(c, p, raw), raw.replace("37.8", "378.5"))
        self.assertEqual(d, saved)
        with self.assertRaises(ValueError):
            restore_copy(c, p, raw + " ")
        with self.assertRaises(ValueError):
            restore_copy(c, dict(p, token="0"), raw)


class EvidenceTests(unittest.TestCase):
    @patch("route.original_ok", return_value=True)
    def test_reads_must_be_same_company_and_block(self, verify):
        logs = rows(READY / "ov_queries.jsonl")
        facts = rows(READY / "industry_evidence.jsonl")
        self.assertEqual(len(facts), 24)
        for fact in facts:
            log = next(
                x for x in logs if x["ticker"] == fact["ticker"] and x["period"] == fact["period"]
            )
            self.assertTrue(accept(log, fact))
            for invalid in (
                [],
                None,
                "ok",
                [None],
                [
                    dict(r, uri="viking://resources/research-reports/000000/document.md")
                    for r in log["reads"]
                ],
            ):
                self.assertFalse(accept(dict(log, reads=invalid), fact))
            self.assertFalse(accept(dict(log, used=False), fact))

    def test_notice_boundaries(self):
        self.assertIsNone(notice.edit_policy("10万元", "10元"))
        self.assertIsNone(notice.edit_policy("-1.2%", "2.3%"))
        self.assertIsNone(notice.edit_policy("3月5日", "3月6日"))
        self.assertIsNone(notice.edit_policy("1万元、2万元", "1万元、3万元"))
        self.assertIsNone(notice.edit_policy("涨幅", "跌幅"))

    def test_unverified_numbers_never_change(self):
        index = Index(rows(READY / "disclosures.jsonl"), verify=lambda fact: False)
        (item,) = claims("2026Q1归母净利润37.8亿元。")
        result = detect(item, index)
        self.assertEqual(result["status"], WAIT)
        self.assertIsNone(suggest(item, result, index)["target"])

    def test_notice_requires_matching_evidence_and_date(self):
        row = dict(
            ticker="000000",
            field="测试",
            notice="1",
            text="金额13元",
            issued="2026-01-02",
            eid="a",
            url="fixture",
            page=1,
        )
        index = notice.NoticeIndex([row], lambda entry: True)
        claim = dict(
            id="case", ticker="000000", field="测试", notice="1", text="金额12元", as_of="2026-01-01"
        )
        self.assertEqual(notice.detect(claim, index)["status"], WAIT)
        claim["as_of"] = row["issued"]
        decision = notice.detect(claim, index)
        proposal = notice.propose(claim, decision, index)
        self.assertTrue(notice.recheck(claim, proposal, index))
        self.assertFalse(notice.recheck(claim, dict(proposal, page=2), index))
        self.assertFalse(notice.recheck(claim, dict(proposal, new="14"), index))

    def test_duplicate_document_is_rejected(self):
        from verify import collect

        item = dict(stage="single", id="A", tp="1", fp="0", fn="0")
        with self.assertRaises(ValueError):
            collect([item, item], 1)


if __name__ == "__main__":
    unittest.main()
