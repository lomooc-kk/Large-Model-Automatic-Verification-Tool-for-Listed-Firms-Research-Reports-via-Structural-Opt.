"""处理一次请求、分片和编号恢复。只接收调用函数，无法访问答案与账本。"""

from dataclasses import dataclass

from engine.messages import focused, parse, split_jobs, indexed, decode

RETRYABLE = {"truncated", "empty", "network", "bad_response", "format"}


@dataclass(frozen=True)
class Collection:
    meta: dict
    first: list
    split: list
    final: list


def require(value, reason):
    if not value:
        raise ValueError(reason)


def collect(doc, model, get, part, *, partial=False):
    """get 只依赖请求，不接触参考答案。最后一级失败后保留规则结果并明确标记。"""
    did = doc["doc_id"]
    first = get(model, "focus-" + part, did, focused(doc), 32768)
    candidates, status = parse(first)
    if not partial:
        require(status not in ("missing", "pending"), "首轮请求未完成")
    chunks, complete, retries = [], [], []
    final_status = status
    if status in RETRYABLE:
        successful = True
        for i, (phase, key, prompt, cap) in enumerate(split_jobs(doc, part)):
            reply = get(model, phase, key, prompt, cap)
            section, code = parse(reply)
            chunks.extend(section)
            detail = dict(split=i + 1, status=code, seq=reply["seq"] if reply else None)
            if code in ("truncated", "empty", "format", "bad_response", "network"):
                texts, question, limit = indexed(doc, i)
                second = get(model, "index-" + part, key, question, limit)
                section, code = decode(second, texts)
                detail.update(index_status=code, index_seq=second["seq"] if second else None)
            if not partial:
                require(code not in ("pending", "missing"), "补查未结束 " + key)
            successful &= code == "ok"
            retries.append(detail)
            complete.extend(section)
        final_status = "recovered" if successful else "incomplete"
    else:
        chunks = complete = candidates
    record = dict(
        document_id=did,
        model=model,
        scene=doc["scene"],
        status=status,
        final_status=final_status,
        retries=retries,
        call=first["seq"] if first else None,
    )
    return Collection(record, candidates, chunks, complete)
