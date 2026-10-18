"""Opt-in orchestration: repeated sampling + Wilson intervals for text review.

``detect_text`` runs the model once; a single call has no estimable sampling
variance. ``detect_text_sampled`` runs the same document ``trials`` times and
merges the candidate lists with ``consensus.merge_reports``, attaching a
``confidence`` block (Wilson interval) and a ``decision_band`` to every
candidate.

``trials=1`` keeps the existing single-run behaviour byte-for-byte. Higher
``trials`` is opt-in and multiplies model cost by K, so callers must budget it
explicitly. The interval describes run-to-run agreement only; it never
confirms, drops or retypes a candidate, and the deterministic confirmation
path is unchanged.
"""
from __future__ import annotations

from typing import Callable

from .consensus import merge_reports
from .text_review import detect_text
from .uncertainty import Interval, decide


def detect_text_sampled(content: str, *, document_id: str, trials: int = 1,
                        chat: Callable | None = None, **kwargs) -> dict:
    """Run ``detect_text`` ``trials`` times and merge candidate agreement.

    ``chat`` is the budgeted callable forwarded to ``detect_text``. Without a
    model there is no sampling variance, so a single pass is returned with a
    ``consensus`` note instead of burning K identical rule-only runs.
    """
    if type(trials) is not int or trials < 1:
        raise ValueError("trials must be a positive integer")
    if trials == 1 or chat is None or kwargs.get("detector") == "legacy_rules":
        report = detect_text(content, document_id=document_id, chat=chat, **kwargs)
        if trials > 1 and chat is None:
            report.setdefault("consensus", {
                "runs": 1, "method": "wilson",
                "note": "no model chat available; repeated sampling was not performed",
            })
        return report

    runs = [detect_text(content, document_id=document_id, chat=chat, **kwargs)
            for _ in range(trials)]
    report = merge_reports(runs)
    for candidate in report.get("errors", []):
        conf = candidate.get("confidence")
        if not conf:
            continue
        interval = Interval(
            votes=int(conf.get("votes", 0)),
            trials=int(conf.get("trials", 0)),
            p=float(conf.get("p", 0.0)),
            lo=float(conf.get("lo", 0.0)),
            hi=float(conf.get("hi", 0.0)),
        )
        candidate["decision_band"] = decide(interval)
    coverage = report.setdefault("coverage", {})
    coverage["sampling_runs"] = trials
    coverage["sampling_note"] = "confidence interval describes run-to-run agreement only; not business correctness"
    return report
