"""只有这里加载仓库内的原规则。普通检查不会触发评分器或题库加载。"""

import sys
from core import FINAL
from engine.messages import packed

INPUT_LIMIT = 934464


def connect():
    for path in (FINAL / "pdfparse/src", FINAL / "factcheck/src", FINAL):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))


def detect_text(*args, **kwargs):
    connect()
    from yjcheck.text_review import detect_text as detect

    return detect(*args, **kwargs)


def validated(report, text):
    """拒绝移位和改写的引用。错误仍计入待核，不能当作没有候选。"""

    def valid(span):
        if not isinstance(span, dict):
            return False
        a, b = span.get("start"), span.get("end")
        return (
            type(a) is int
            and type(b) is int
            and 0 <= a < b <= len(text)
            and text[a:b] == span.get("text")
        )

    result = []
    items = report.get("errors", [])
    for item in items if isinstance(items, list) else [None]:
        if not isinstance(item, dict):
            item = dict(error_type="invalid_prediction")
        spans = item.get("spans")
        if not isinstance(spans, list) or not spans or not all(map(valid, spans)):
            item = dict(item, spans=[], invalid_anchor=True)
        result.append(item)
    return dict(report, errors=result)


def reproduce(d, errors, rules=False):
    connect()
    from yjcheck.review_hints import all_review_hints

    def answer(*args, **kwargs):
        return dict(content=packed({"errors": errors}), trace={"status": "ok", "finish_reason": "stop"})

    result = detect_text(
        d["content"],
        document_id=d["doc_id"],
        scene=d["scene"],
        detector="hybrid" if rules else "model_direct",
        max_input_tokens=INPUT_LIMIT,
        chat=answer,
    )
    view = all_review_hints(validated(result, d["content"]))
    return [
        dict(
            error_type=e["error_type"],
            spans=e.get("spans", []),
            source=e.get("detector_id", ""),
            status=e.get("status", ""),
        )
        for e in view["errors"]
    ]
