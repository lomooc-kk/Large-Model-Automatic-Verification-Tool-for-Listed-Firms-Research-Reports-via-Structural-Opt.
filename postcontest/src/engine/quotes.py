"""原句定位、候选合并和分类。基于本轮回放保留评分口径。"""

from copy import deepcopy
import re
import unicodedata


def span(text, a, b):
    return {"start": a, "end": b, "text": text[a:b]}


def normalize(s):
    chars = []
    pos = []
    for i, c in enumerate(s):
        for sub in unicodedata.normalize("NFKC", c):
            if not sub.isspace():
                pos.append(i)
                chars.append(sub)
    return "".join(chars), pos


def recover(text, quote):
    """只接纳逐字相同或去掉空白、全半角差异后唯一的定位，不作模糊猜测。"""
    if not quote:
        return None
    if text.find(quote) >= 0 and text.find(quote) == text.rfind(quote):
        a = text.index(quote)
        return span(text, a, a + len(quote))
    hay, offsets = normalize(text)
    needle, _ = normalize(quote)
    if len(needle) < 4 or hay.find(needle) < 0 or hay.find(needle) != hay.rfind(needle):
        return None
    a = hay.index(needle)
    return span(text, offsets[a], offsets[a + len(needle) - 1] + 1)


def extend(text, s):
    """将局部引用补至最近分句边界，只取同一句中的上下文，保留精确内层锚点。"""
    a, b = s["start"], s["end"]
    separators = "；。！？\n"
    lo, hi = a, b
    while lo > 0 and text[lo - 1] not in separators and a - lo < 90:
        lo -= 1
    if text[b - 1] not in separators:
        while hi < len(text) and text[hi] not in separators and hi - b < 90:
            hi += 1
        if hi < len(text) and text[hi] in separators:
            hi += 1
    if hi - lo > max(220, b - a + 80):
        return s
    return span(text, lo, hi)


def overlap(a, b):
    return max(
        (
            max(0, min(x["end"], y["end"]) - max(x["start"], y["start"]))
            / max(1, min(x["end"] - x["start"], y["end"] - y["start"]))
            for x in a["spans"]
            for y in b["spans"]
        ),
        default=0,
    )


def prepare(d, errors):
    text = d["content"]
    candidates = []
    for e in errors:
        spans = [recover(text, t["text"]) for t in e["spans"]]
        if not spans or not all(spans):
            candidates.append(
                dict(
                    error_type=e["error_type"],
                    spans=[],
                    source="unlocated",
                    quotes=[t["text"] for t in e["spans"]],
                )
            )
            continue
        c = dict(
            error_type=e["error_type"],
            spans=[extend(text, x) for x in spans],
            anchors=spans,
            source="model",
        )
        candidates.append(c)
    return candidates


def unique(items):
    kept = []
    for e in sorted(items, key=lambda r: -sum(x["end"] - x["start"] for x in r["spans"])):
        if any(
            x["error_type"] == e["error_type"]
            and overlap(x, e) >= 0.9
            and len(e["spans"]) == len(x["spans"])
            for x in kept
        ):
            continue
        kept.append(e)
    return kept


DATE_GAP = re.compile(
    r"(?<![\d.])[12]\d{2}年(?=以来|公司|集团|度|[，,。]|[1-9]月|上半年|下半年|量产|[一二三四]季)"
)
DATE_UNIT = re.compile(r"(?<!\d)20\d{2}年(?:1[012]|[1-9])(?:秒|分钟|小时)(?![钟内后前])")
LEFT_OPEN = re.compile(r"(?:→|->)\s*[）)]")
EMPTY_FIELD = re.compile(r"《\s*》|[（(]\s*[）)]")
SUBJECT_FORMAT = re.compile(
    r"@|https?[:：]|网址|传真|手机号|股票代码|电话|(?:19|20)\d{2}[/.-]\d{1,2}[/.-]\d{1,2}"
)


def screen(text, candidates, rules, *, merge=unique):
    """财务项与文字编辑建议分别输出。保留第二栏和原始候选作全量复核。"""
    flags = list(rules)
    for pattern, label in [
        (DATE_GAP, "时间信息非法"),
        (DATE_UNIT, "数值单位错误"),
        (LEFT_OPEN, "金融要素缺失"),
    ]:
        for match in pattern.finditer(text):
            point = span(text, *match.span())
            flags.append(
                dict(
                    error_type=label,
                    spans=[extend(text, point)],
                    anchors=[point],
                    source="local.pattern",
                )
            )
    side = []
    main = []
    for original in merge(flags + candidates):
        e = deepcopy(original)
        kind = e["error_type"]
        snippets = [s["text"] for s in e.get("anchors", e["spans"])]
        quoted = " ".join(snippets)
        rationale = None
        if not e["spans"]:
            rationale = "无法唯一定位"
        elif kind == "错别字":
            rationale = "一般文字校对"
        elif kind == "格式错误" and not SUBJECT_FORMAT.search(quoted):
            rationale = "缺少可核查的属性格式"
        elif kind == "冗余语句" and not (
            e["source"] == "local.repeat"
            or e["source"].startswith("verified.")
            or re.search(r"(.{5,100})[，。；,、\s]*\1", quoted)
            or len(snippets) > 1
            and len(set(snippets)) < len(snippets)
        ):
            rationale = "仅有语意相近，未见逐字重复"
        elif kind in ("数值缺失", "时间信息非法") and DATE_UNIT.search(quoted):
            e["error_type"] = "数值单位错误"
        elif kind in ("数值缺失", "时间矛盾") and DATE_GAP.search(quoted):
            e["error_type"] = "时间信息非法"
        elif kind in ("金融要素缺失", "法规引用错误") and EMPTY_FIELD.search(quoted):
            e["error_type"] = "属性值缺失错误"
        if rationale:
            side.append(dict(e, review_reason=rationale))
        else:
            main.append(e)
    return merge(main), side
