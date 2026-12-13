"""精确文本线索。仅生成原文定位，绝不据此替换文稿。"""

from datetime import date
import re

from .quotes import span, extend, screen

REPEAT = re.compile(r"(?P<word>[\u4e00-\u9fff]{4,32}?)(?P=word)")
MISSING = re.compile(
    r"(?:营业总?收入|归母净利润|扣非归母净利润|合同金额|净资产|总资产|净利润|营收|销售额|采购额)"
    r"(?:约为|为|达|合计|人民币|约|：|:)+(?:\s|_)*"
    r"(?:万亿元|亿元|千元|百万元|万元|元)(?=[，,。；;、）)\s]|$)"
)
# 只标记未闭合的列举或明显空位，不猜省略的是哪家公司、产品或指标。
ELEMENT = re.compile(
    r"(?:[，,；;、]\s*(?:比如|例如|如|主要包括|包括|分别为|依次为|分为|涵盖)\s*[。；;]"
    r"|[“「][^“”「」。；;\n+＋]{1,36}(?:[+＋][^“”「」。；;\n+＋]{1,36}){1,10}[+＋]\s*[”」]"
    r"|(?:万元|亿元|元/吨|万台|万辆|万吨|%|％)\s*[，,]\s*[，,。])"
)
GLOSSARY = {
    "市盈率": "PE",
    "市净率": "PB",
    "市销率": "PS",
    "净资产收益率": "ROE",
    "总资产收益率": "ROA",
    "每股收益": "EPS",
    "每股净资产": "BVPS",
}
TERM = re.compile(
    r"(" + "|".join(GLOSSARY) + r")\s*[（(]\s*(" + "|".join(GLOSSARY.values()) + r")\s*[)）]",
    re.I,
)
WEEKDAY = re.compile(
    r"(?<!\d)(20\d\d)年(\d{1,2})月(\d{1,2})日\s*[（(](?:星期|周)([一二三四五六日天])[)）]"
)


def cues(text):
    for kind, pattern, source in (
        ("冗余语句", REPEAT, "repeat"),
        ("数值缺失", MISSING, "missing"),
        ("金融要素缺失", ELEMENT, "element"),
        ("术语误用", TERM, "term"),
        ("时间信息非法", WEEKDAY, "weekday"),
    ):
        for hit in pattern.finditer(text):
            if source == "term" and GLOSSARY[hit[1]] == hit[2].upper():
                continue
            if source == "repeat" and len(set(hit["word"])) < 3:
                continue
            if source == "weekday":
                try:
                    actual = date(*map(int, hit.group(1, 2, 3))).weekday()
                    if "一二三四五六日"[actual] == hit[4].replace("天", "日"):
                        continue
                except ValueError:
                    pass
            point = span(text, *hit.span())
            yield dict(
                error_type=kind, spans=[extend(text, point)], anchors=[point], source="local." + source
            )


def review(text, model, rules):
    """生产入口保留原来的去重策略。"""
    return screen(text, model, [*rules, *cues(text)])
