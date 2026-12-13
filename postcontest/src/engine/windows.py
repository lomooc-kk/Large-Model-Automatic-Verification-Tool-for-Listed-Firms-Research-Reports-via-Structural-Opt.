"""超过单次上限的正文按原文偏移切分，尽量留完整句及一小段上下文。"""

from dataclasses import dataclass
from .messages import focused, packed
from .quotes import prepare, extend, span


@dataclass(frozen=True)
class Window:
    start: int
    end: int
    hard_cut: bool

    def doc(self, parent, number):
        if self.start == 0 and self.end == len(parent["content"]):
            return parent
        return dict(
            parent,
            content=parent["content"][self.start : self.end],
            doc_id=parent["doc_id"] + "-w" + str(number),
        )


def plan(doc, limit=30000):
    text = doc["content"]
    if not text:
        raise ValueError("空原文")
    overhead = len(packed(focused(dict(doc, content=""))).encode())
    available = limit - overhead
    if available < 256:
        raise ValueError("题面无法容纳有效分片")
    if len(packed(focused(doc)).encode()) <= limit:
        return [Window(0, len(text), False)]
    # 保留空间给编号、切分和边界字符。以 JSON UTF-8 字节而非字符数计上限。
    cap = min(available, 18000)
    result = []
    a = 0
    while a < len(text):
        b, used, last, prior = a, 0, a, a
        while b < len(text):
            used += len(packed(text[b]).encode()) - 2
            if used > cap:
                break
            if text[b] in "。！？\n":
                prior, last = last, b + 1
            b += 1
        hard = b < len(text) and last - a < (b - a) // 2
        if b < len(text) and not hard:
            b = last
        result.append(Window(a, b, hard))
        if b == len(text):
            break
        # 只有带入上一句仍有充足空间时才重叠。超长单句按连续偏移切，标明需要人看边界。
        a = prior if not hard and prior > a and b - prior <= min(320, cap // 24) else b
    return result


def reanchor(doc, window, errors):
    text = doc["content"]
    fragment = text[window.start : window.end]
    for item in prepare({"content": fragment}, errors):
        if not item["spans"]:
            yield dict(item, search_range=[window.start, window.end])
            continue
        anchors = [
            span(text, x["start"] + window.start, x["end"] + window.start) for x in item["anchors"]
        ]
        yield dict(item, anchors=anchors, spans=[extend(text, x) for x in anchors])
