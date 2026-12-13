"""只做证据准入、匹配和单位统一。独立于预测、修订及标签。"""

from collections import defaultdict
from core import D, SCALE, DIMENSION, match_key, decimals, fmt


def original_ok(fact):
    from adapters.disclosure import original_ok as verify

    return verify(fact)


def comparable(unit, other):
    return unit in DIMENSION and DIMENSION[unit] == DIMENSION.get(other)


def converted(e, unit):
    return D(e["value"]) * SCALE[e["unit"]] / SCALE[unit]


def supporting_scale(e, c):
    # 值均为十进制，只有声明比披露精细时才检查证据分辨率。
    if e["kind"] != "amount" or "current" not in e:
        return True
    source_step = D(SCALE[e["unit"]]).scaleb(-decimals(e["value"]))
    claim_step = D(SCALE[c["unit"]]).scaleb(-decimals(c["value"]))
    return source_step <= claim_step


class Index:
    def __init__(self, records, *, verify=original_ok):
        self.verify = verify
        self.by_key = defaultdict(list)
        self.by_issuer = defaultdict(list)
        for e in records:
            self.by_key[match_key(e)].append(e)
            self.by_issuer[e["ticker"]].append(e)

    def select(self, c):
        if c["mode"] != "actual":
            return None, "非实绩"
        found = self.by_key.get(match_key(c), [])
        if not found:
            return None, "缺少同口径证据"
        usable = [e for e in found if e["issued"] <= c["as_of"]]
        if not usable:
            return None, "证据晚于声明"
        if any(not comparable(e["unit"], c["unit"]) for e in usable):
            return None, "量纲不符"
        if len({converted(e, c["unit"]) for e in usable}) > 1:
            return None, "多源冲突"
        if not all(self.verify(e) for e in usable):
            return None, "原文回查失败"
        if any(e.get("qualifier") and e["qualifier"] not in c["text"] for e in usable):
            return None, "原文范围限定不全"
        return max(usable, key=lambda e: e["issued"]), ""

    def ambiguity(self, c, e):
        """只在修订环节使用，识别有其他解释的金额，阻止直接换数。"""
        if c["kind"] != "amount" or "current" not in e:
            return ""
        dp = decimals(c["value"])
        shown = D(c["value"])

        def equal(value):
            return D(fmt(value, dp)) == shown

        if equal(D(e["prior"]) * SCALE[e["unit"]] / SCALE[c["unit"]]):
            return "原数与上年同期相符"
        if any(
            equal(converted(e, u))
            for u in ("元", "千元", "万元", "百万元", "亿元")
            if SCALE[u] != SCALE[c["unit"]]
        ):
            return "可能写错单位"
        related = {
            "归母净利润": "扣非归母净利润",
            "扣非归母净利润": "归母净利润",
            "营业收入": "营业总收入",
            "营业总收入": "营业收入",
        }
        for other in self.by_issuer[c["ticker"]]:
            if (
                other["metric"] == related.get(c["metric"])
                and other["period"] == c["period"]
                and other["issued"] <= c["as_of"]
                and other["kind"] == c["kind"]
                and other["scope"] == c["scope"]
                and equal(converted(other, c["unit"]))
            ):
                return "原数与" + other["metric"] + "相符"
        return ""
