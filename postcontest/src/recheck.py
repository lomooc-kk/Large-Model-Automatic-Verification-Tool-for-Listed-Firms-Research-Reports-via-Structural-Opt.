"""复检只读原始判定和修改副本，独立检查复原与证据。"""

from core import YES, sha
from detect import detect


def recheck(c, proposal, index):
    """复检只返回校验结果。保留原决策，校验失败时不得交付修改。"""
    if not proposal.get("target"):
        return dict(id=c["id"], verified=False, restored=False)
    p = proposal
    start, end = p["start"], p["end"]
    text = p["preview"]
    undo = text[:start] + p["old"] + text[start + len(p["token"]) :]
    restored = sha(undo) == p["original_sha256"] == c["text_sha256"] and undo == c["text"]
    revised = {
        **c,
        "text": text,
        "end": start + len(p["token"]),
        "token": p["token"],
        "value": p["target"],
        "text_sha256": sha(text),
    }
    decision = detect(revised, index)
    ok = (
        p["id"] == c["id"]
        and restored
        and sha(text) == p["preview_sha256"]
        and decision["status"] == YES
        and decision["eid"] == p["eid"]
        and start == c["start"]
        and end == c["end"]
    )
    return dict(id=c["id"], verified=ok, restored=restored, after=decision["status"])
