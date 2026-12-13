"""按就近的期间和口径抽取单公司的业绩段。保留用户原文的绝对坐标。"""

import re
from core import claim, sha
from extract import AMOUNT, NAMES, RATE, period_of

PERIOD = re.compile(
    r"(?<!\d)(20\d\d|\d\d)年?(Q[1-4]|H[12]|第?[一二三四]季度|一季报|半年报|上半年|下半年|年报|全年|业绩|前三季度)"
)
TERMS = {
    "Q1": "Q1",
    "一季度": "Q1",
    "第一季度": "Q1",
    "一季报": "Q1",
    "上半年": "H1",
    "H1": "H1",
    "半年报": "H1",
    "年报": "FY",
    "全年": "FY",
    "业绩": "FY",
}
SCOPE = re.compile(
    r"子公司|分公司|母公司|分部|板块|境外|国内|海外|业务|产品|渠道|地区|分项|其中|单体|本部"
)
FORECAST = re.compile(r"预计|预期|预测|指引|有望|目标|估计")
BOUNDARY = re.compile(r"[。！？，,；;\n]")


def compact(raw):
    indexes = [i for i, c in enumerate(raw) if not c.isspace()]
    return "".join(raw[i] for i in indexes).replace("，", ","), indexes


def status(text, pos, paragraph=0):
    # 期间可在同一句的多个分句间沿用，跨句不沿用。数字转写或未指定季度不猜期间。
    start = max(paragraph, max(text.rfind(c, 0, pos) for c in "。！？") + 1)
    left = text[start:pos]
    # “较上期增速提升”中的日期只描述比较基期，不切换后续实绩的所属期间。
    found = list(PERIOD.finditer(left))
    marks = [m for m in found if not re.search(r"(?:较|相比|对比|比|相对)$", left[: m.start()])]
    if marks:
        m = marks[-1]
        suffix = TERMS.get(m[2])
        when = ("20" + m[1][-2:] + suffix) if suffix else None
        if re.search(r"(?:和|及|、|与)$", left[: m.start()]) and len(marks) > 1:
            when = None
    else:
        when = None if found else period_of(left)
    clause = BOUNDARY.split(left)[-1]
    if not when or re.search(r"(?:Q[234]|第?[二三四]季度|前三季度|下半年|H2)", clause):
        return "unknown", "期间不足或暂不支持"
    recent = left[marks[-1].start() :] if marks else left
    lead = left[: marks[-1].start()] if marks else ""
    context = BOUNDARY.split(lead.rstrip(",；;"))[-1] + recent
    if FORECAST.search(context) or FORECAST.search(clause):
        return when, "非实绩"
    if SCOPE.search(clause) or re.search(r"子公司|分部|母公司|板块|单体|本部", context):
        return when, "非合并或局部口径"
    return when, ""


def extract_scoped(passage):
    text, offsets = compact(passage["text"])
    results = []
    # 空行分隔独立段落，单个换行可能是 PDF 排版产生的折行。
    breaks = iter(
        i
        for i in range(1, len(offsets))
        if passage["text"][offsets[i - 1] + 1 : offsets[i]].count("\n") >= 2
    )
    boundary = next(breaks, len(text))
    start = 0
    for m in AMOUNT.finditer(text):
        while boundary <= m.start():
            start = boundary
            boundary = next(breaks, len(text))
        metric = NAMES.get(m[1], m[1])
        when, why = status(text, m.start(), start)
        # 收入可能是利息收入、服务收入、产品收入。该词只有在明确的公司语境下才能归为营业收入。
        if m[1] == "收入" and not re.search(
            r"(?:公司|集团|实现|实现总|合并|录得|^|[。；,])$", text[: m.start()]
        ):
            why = "收入未指明为营业收入"

        def emit(kind, a, b, number, unit, direction=""):
            ident = f"{passage['report_id']}/{metric}/{kind}/{offsets[a]}"
            item = claim(
                ident,
                (passage["ticker"], when, "合并", metric, kind),
                text,
                a,
                b,
                number,
                unit,
                passage["as_of"],
                direction=direction,
                company=passage["company"],
                report_id=passage["report_id"],
                source=passage["url"],
                page=passage["page"],
                source_sha256=passage["pdf_sha256"],
                page_offset=passage["page_offset"],
                mode="forecast" if why == "非实绩" else "actual",
            )
            item.update(
                raw_start=offsets[a],
                raw_end=offsets[b - 1] + 1,
                raw_sha256=sha(passage["text"]),
                extraction_hold=why,
            )
            results.append(item)

        emit("amount", m.start(2), m.end(2), m[2], m[3])
        r = RATE.match(text, m.end())
        if r:
            val = r[2].lstrip("+")
            if r[1] in ("增长", "增加") and r[2].startswith("-"):
                why = "变化方向与符号冲突"
            if r[1] in ("下滑", "下降", "减少"):
                if r[2].startswith(("+", "-")):
                    why = "变化方向与符号冲突"
                    val = r[2]
                else:
                    val = "-" + val
            emit("yoy", r.start(2), r.end(2), val, "%", r[1] or "")
    return results


def restore_copy(claim, proposal, raw):
    """副本用原文重新拼接。保留原稿空白、行分隔和标点。"""
    if not proposal.get("target"):
        return None
    a, b = claim["raw_start"], claim["raw_end"]
    changed = raw[:a] + proposal["token"] + raw[b:]
    if (
        sha(raw) != claim["raw_sha256"]
        or compact(raw[a:b])[0] != proposal["old"]
        or compact(changed)[0] != proposal["preview"]
    ):
        raise ValueError("用户原始位置与核查副本不符")
    return changed
