"""独立比对检错、原始披露和修订请求。仅在三者吻合且复检通过时放行。"""

from decimal import Decimal, InvalidOperation
from core import WAIT, NO
from detect import detect
from repair import suggest
from recheck import recheck


def equal_value(x, y):
    try:
        return Decimal(x).is_finite() and Decimal(x) == Decimal(y)
    except (ValueError, TypeError, InvalidOperation):
        return False


def route(claim, model_status, replacement, index):
    decision = detect(claim, index)
    status = decision["status"]
    record = dict(
        id=claim["id"],
        model_status=model_status,
        local=status,
        eid=decision["eid"],
        reason=decision["reason"],
        state=WAIT,
        proposal=None,
    )
    if status != model_status:
        return dict(record, reason="模型与披露核验未达成一致")
    if status != NO:
        return dict(record, state=status)
    proposal = suggest(claim, decision, index)
    if not proposal.get("target"):
        return dict(record, reason=proposal["reason"])
    if (
        not replacement
        or not replacement["verified"]
        or not equal_value(replacement["model_replacement"], proposal["target"])
    ):
        return dict(record, reason="缺少已复检的同值修订")
    result = recheck(claim, proposal, index)
    if not (result["verified"] and result["restored"]):
        return dict(record, reason="复检或还原失败")
    return dict(
        record, state=NO, proposal=proposal, repair_seq=replacement["seq"], reason=proposal["reason"]
    )
