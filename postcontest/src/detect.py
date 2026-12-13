"""只输出判断和证据编号。内部比较不向下游传递替换值。"""

from decimal import ROUND_DOWN
from core import D, YES, NO, WAIT, SCALE, decimals, fmt, sha
from evidence import converted, supporting_scale


def intact(c):
    start, end = c["start"], c["end"]
    token = c["token"]
    if not (
        0 <= start < end <= len(c["text"])
        and c["text"][start:end] == token
        and sha(c["text"]) == c["text_sha256"]
        and c["text"][end:].startswith(c["unit"])
    ):
        return False
    direction = c.get("direction", "")
    if direction and not c["text"][:start].endswith(direction):
        return False
    sign = -1 if direction in ("下滑", "下降", "减少") else 1
    return D(token) * sign == D(c["value"])


def detect(c, index):
    result = dict(id=c["id"], text_sha256=c["text_sha256"], status=WAIT, eid=None)
    if c.get("extraction_hold"):
        return dict(result, reason=c["extraction_hold"])
    if not intact(c):
        return dict(result, reason="原文或偏移失效")
    e, why = index.select(c)
    if not e:
        return dict(result, reason=why)
    result.update(eid=e["eid"])
    match = D(fmt(converted(e, c["unit"]), decimals(c["value"]))) == D(c["value"])
    if not supporting_scale(e, c):
        # 披露只到整亿时，不能确认研报多写的一位小数；数量级明显不符仍可报冲突。
        source_step = D(SCALE[e["unit"]]).scaleb(-decimals(e["value"])) / SCALE[c["unit"]]
        if abs(converted(e, c["unit"]) - D(c["value"])) <= source_step / 2:
            return dict(result, reason="披露精度不足")
    if not match and c["kind"] == "amount":
        cut = converted(e, c["unit"]).quantize(D(1).scaleb(-decimals(c["value"])), rounding=ROUND_DOWN)
        if cut == D(c["value"]):
            return dict(result, reason="截尾与四舍五入结果不同")
    return dict(result, status=YES if match else NO, reason="同口径吻合" if match else "同口径数值不符")
