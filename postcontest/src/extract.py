"""抽取单家公司、单个报告期的业绩段。保留金额、同比方向、原文偏移；不把环比放进同比。"""

import re
from core import claim, require

NAMES = {"收入": "营业收入", "营收": "营业收入", "总营收": "营业总收入", "扣非净利润": "扣非归母净利润"}
AMOUNT = re.compile(
    r"(扣非归母净利润|扣非净利润|归母净利润|营业总收入|营业收入|总营收|营收|收入)"
    r"(?:为|约为|达)?([+-]?\d+(?:\.\d+)?)(亿元?|百万元|万元|千元|元)"
)
RATE = re.compile(
    r"(?:[,（](?:同环比|同比)(?:分别|大幅)?|（(?=[+-]))"
    r"(增长|增加|下滑|下降|减少)?([+-]?\d+(?:\.\d+)?)%"
)


def period_of(text):
    year = re.search(r"(?<!\d)(20\d\d|\d\d)(?=年|Q1|H1|第一季度)", text)
    if not year:
        return None
    y = "20" + year[1][-2:]
    if re.search(r"Q1|一季度|一季报", text):
        return y + "Q1"
    if re.search(r"H1|半年|上半年", text):
        return y + "H1"
    if re.search(r"年报|年业绩|年全年", text):
        return y + "FY"
    return None


def extract(passage):
    text = passage["text"]
    if re.search(r"Q[234]|[二三四]季度|半年报.{0,60}年报", text):
        return []
    if (
        len(set(re.findall(r"20\d\d(?=年?(?:第?一季度|一季报|上半年|半年报|Q1|H1|年报|业绩))", text)))
        > 1
    ):
        return []
    period = period_of(text)
    if not period:
        return []
    mode = "forecast" if re.search(r"预计|预期|预测|指引", text) else "actual"
    rid = passage["report_id"]
    common = dict(
        report_id=rid,
        company=passage["company"],
        source=passage["url"],
        page=passage["page"],
        source_sha256=passage["pdf_sha256"],
        page_offset=passage["page_offset"],
        mode=mode,
    )
    results = []
    for m in AMOUNT.finditer(text):
        metric = NAMES.get(m[1], m[1])

        def emit(kind, start, end, number, unit, direction=""):
            key = (passage["ticker"], period, "合并", metric, kind)
            item = claim(
                f"{rid}/{metric}/{kind}",
                key,
                text,
                start,
                end,
                number,
                unit,
                passage["as_of"],
                direction=direction,
                **common,
            )
            results.append(item)

        emit("amount", m.start(2), m.end(2), m[2], m[3])
        r = RATE.match(text, m.end())
        if r:
            v = r[2].lstrip("+")
            if r[1] in ("增长", "增加") and r[2].startswith("-"):
                continue
            if r[1] in ("下滑", "下降", "减少"):
                if r[2].startswith(("+", "-")):
                    continue
                v = "-" + v
            emit("yoy", r.start(2), r.end(2), v, "%", r[1] or "")
    require(len({x["id"] for x in results}) == len(results), rid + " 有多个同指标，需先拆分期间")
    return results
