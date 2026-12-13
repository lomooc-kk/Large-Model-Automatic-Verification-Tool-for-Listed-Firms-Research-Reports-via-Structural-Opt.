"""回查指定更正公告中的同一字段。只适用于已经对齐项目的原文片段。"""

from collections import defaultdict
from datetime import date
import re
from hashlib import sha256

KEYS = ("ticker", "notice", "field")


def key(record):
    return tuple(record[k] for k in KEYS)


def digest(text):
    return sha256(text.encode()).hexdigest()


class NoticeIndex:
    def __init__(self, rows, verify):
        self.verify = verify
        self.index = defaultdict(list)
        for item in rows:
            self.index[key(item)].append(item)

    def lookup(self, c):
        items = self.index.get(key(c), ())
        if len(items) != 1:
            return None, "缺少唯一对应项目"
        e = items[0]
        if date.fromisoformat(e["issued"]) > date.fromisoformat(c["as_of"]):
            return None, "更正晚于核查日"
        if not self.verify(e):
            return None, "公告原页或版本不符"
        return e, ""


def detect(claim, index):
    result = dict(id=claim["id"], original=digest(claim["text"]), eid=None, status="待核")
    e, reason = index.lookup(claim)
    if not e:
        return dict(result, reason=reason)
    same = claim["text"] == e["text"]
    return dict(
        result,
        eid=e["eid"],
        status="一致" if same else "冲突",
        reason="原文一致" if same else "同一指定项目与更正原文有差异",
    )


def edit_policy(text, corrected):
    # 表格转成纯文本后相邻列可能连在一起。只把两端都能唯一确定的独立数值列为建议。
    token = re.compile(r"(?<![\d.,])[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\d.,])")
    old, new = list(token.finditer(text)), list(token.finditer(corrected))
    if token.sub("#", text) != token.sub("#", corrected) or len(old) != 1 or len(new) != 1:
        return None
    if any(u in text for u in ("年", "月", "日", "星期")):
        return None
    a, b = old[0], new[0]
    if a[0].startswith("-") != b[0].startswith("-"):
        return None
    if a[0] == b[0] or text[: a.start()] + b[0] + text[a.end() :] != corrected:
        return None
    if max(len(a[0].partition(".")[2]), len(b[0].partition(".")[2])) > 4:
        return None
    return a.start(), a.end(), a[0], b[0]


def propose(c, decision, index):
    out = dict(id=c["id"], action="待核", preview=None)
    if decision["id"] != c["id"] or digest(c["text"]) != decision["original"]:
        return dict(out, reason="原文已变化")
    if decision["status"] != "冲突":
        return dict(
            out, action="保留" if decision["status"] == "一致" else "待核", reason=decision["reason"]
        )
    e, why = index.lookup(c)
    if not e or e["eid"] != decision["eid"]:
        return dict(out, reason=why or "来源变化")
    edit = edit_policy(c["text"], e["text"])
    if not edit:
        return dict(
            out, reason="涉及范围、方向、单位、时间或多列，交给人工", eid=e["eid"], page=e["page"]
        )
    a, b, old, new = edit
    return dict(
        out,
        action="建议副本",
        start=a,
        end=b,
        old=old,
        new=new,
        preview=c["text"][:a] + new + c["text"][b:],
        original=decision["original"],
        eid=e["eid"],
        page=e["page"],
        source=e["url"],
    )


def recheck(c, patch, index):
    if not patch.get("preview") or patch["id"] != c["id"]:
        return False
    a, b, text = patch["start"], patch["end"], c["text"]
    e, _ = index.lookup(c)
    if not e or patch["eid"] != e["eid"] or patch["source"] != e["url"] or patch["page"] != e["page"]:
        return False
    undo = patch["preview"][:a] + patch["old"] + patch["preview"][a + len(patch["new"]) :]
    return (
        0 <= a < b <= len(text)
        and text[a:b] == patch["old"]
        and undo == text
        and digest(text) == patch["original"]
        and patch["preview"] == e["text"]
        and edit_policy(text, e["text"]) == (a, b, patch["old"], patch["new"])
    )
