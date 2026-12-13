"""只从原文、冲突定位和独立披露生成建议。只生成副本，不能改变检测结论。"""

from core import D, NO, YES, decimals, fmt, sha
from detect import intact
from evidence import converted, supporting_scale
from recheck import recheck as recheck  # 兼容旧入口


def suggest(c, decision, index):
    result = dict(id=c["id"], action="保留", reason="无冲突", target=None)

    def hold(why):
        return dict(result, action="复核", reason=why)

    if decision["status"] != NO:
        return result if decision["status"] == YES else hold(decision["reason"])
    if c["id"] != decision["id"] or c["text_sha256"] != decision["text_sha256"] or not intact(c):
        return hold("原稿已变化")
    e, reason = index.select(c)
    if not e:
        return hold(reason)
    if decision.get("eid") and decision["eid"] != e["eid"]:
        return hold("证据版本已变化")
    result.update(eid=e["eid"], source=e["url"], page=e["page"], pdf_sha256=e["pdf_sha256"])
    if not supporting_scale(e, c):
        # 缺精度的单位错置也不得直接改写。
        return hold(index.ambiguity(c, e) or "披露精度不足")
    ambiguity = index.ambiguity(c, e)
    if ambiguity:
        return hold(ambiguity)
    target = fmt(converted(e, c["unit"]), decimals(c["value"]))
    if D(target) == D(c["value"]):
        return hold("复核未支持修改")
    direction = c.get("direction")
    if direction and ((D(target) < 0) != (direction in ("下滑", "下降", "减少"))):
        return hold("数值和方向词需联动")
    token = target.lstrip("-") if direction else target
    if c["token"].startswith("+") and D(target) > 0:
        token = "+" + token
    start, end = c["start"], c["end"]
    copy = c["text"][:start] + token + c["text"][end:]
    result.update(
        target=target,
        token=token,
        old=c["token"],
        start=start,
        end=end,
        original_sha256=c["text_sha256"],
        preview=copy,
        preview_sha256=sha(copy),
    )
    if c.get("report_id"):
        return dict(result, action="人工确认建议", reason="原研报保留，需联查相邻比较句")
    return dict(result, action="建议副本", reason="同一披露行可定位到唯一值")
