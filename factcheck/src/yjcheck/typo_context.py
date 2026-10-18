"""Common 错别字 confusion pairs: structured hints + deterministic patterns.

错别字 is a character-level error: a single character is written wrong while
the intended word is still recognisable. Many instances are known confusion
pairs, so they can be (a) surfaced as structured hints for the model and
(b) detected deterministically when the context makes the intended word
unambiguous.

Hints and rules only describe the surface text. They never reach outside the
supplied text, never confirm a business verdict, and never suppress a candidate.
"""
from __future__ import annotations


# Each entry: (wrong_form, correct_form, cross_check note, deterministic_pattern).
# A deterministic_pattern means the wrong form is essentially never correct in
# the matched context, so it can be flagged without a model. A None pattern is
# context-dependent and is only surfaced as a hint.
TYPO_CONFUSION_PAIRS = (
    ("降福", "降幅", "「降福」几乎总是「降幅」（下降幅度）的错别字", r"降福"),
    ("有事有望", "优势有望", "「有事有望」不成立，应为「优势有望」", r"有事有望"),
    ("四一多", "四十多", "数字语境「四一多」应为「四十多」", r"四一多"),
    ("截止", "截至", "「截止」后接具体日期（截止X月X日）时应为「截至」", r"截止\s*\d{1,2}月\s*\d{1,2}日"),
    ("换发", "焕发", "「换发」后接「生命力/新生/光彩」时应为「焕发」", r"换发\s*(?:新|生机|生命力|光彩)"),
    ("己", "已", "「己」后接动词（整体搬迁/处于/开始/经/将）时通常应为「已」", None),
    ("途径", "途经", "「途径」作动词（后接地名）时通常应为「途经」", None),
    ("能量", "能力", "财务语境「盈利能量」应为「盈利能力」", None),
    ("酯", "脂", "化工产品名「碳酸乙烯酯」用「酯」而非「脂」", None),
)


def _clue(text: str, start: int, end: int, offset: int,
          wrong: str, correct: str, note: str) -> dict:
    return {
        "kind": "typo_confusion_clue",
        "scope": "typo_hint_only_not_business_verdict",
        "source": {"start": start + offset, "end": end + offset, "text": text[start:end]},
        "surface_signal": f"出现易错字「{text[start:end]}」，可能应为「{correct}」。",
        "wrong_form": wrong,
        "correct_form": correct,
        "cross_check": note,
        "business_error_proven": False,
        "interpretation": "仅提示该处可能是错别字；需按上下文确认，不能据此直接判定或改写原文。",
    }


def typo_confusion_clues(text: str, *, offset: int = 0, limit: int = 12) -> list[dict]:
    """Return bounded clues for confusion pairs whose wrong form is present."""
    if not isinstance(text, str) or type(offset) is not int or offset < 0 or type(limit) is not int or limit < 0:
        raise ValueError("text, nonnegative integer offset and limit required")
    if limit == 0:
        return []
    clues = []
    for wrong, correct, note, _pattern in TYPO_CONFUSION_PAIRS:
        index = text.find(wrong)
        if index < 0:
            continue
        clues.append(_clue(text, index, index + len(wrong), offset, wrong, correct, note))
        if len(clues) >= limit:
            break
    return sorted(clues, key=lambda clue: clue["source"]["start"])
