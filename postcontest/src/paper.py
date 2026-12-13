"""运行全文检查，输出两栏建议。与题库、对照组和评分器无关。"""

import argparse
from pathlib import Path
from core import rows, write, require, sha
from engine.messages import focused
from engine.collection import collect
from engine.signals import review
from engine.windows import plan, reanchor
from adapters.llm import OUT, MODELS, init, records, payload, lookup
from adapters.competition import reproduce


def analyze(doc, model, get, part="manual", *, partial=True):
    windows = plan(doc)
    anchors, logs = [], []
    for i, window in enumerate(windows, 1):
        local = window.doc(doc, i)
        result = collect(local, model, get, part, partial=partial)
        anchors.extend(reanchor(doc, window, result.final))
        logs.append(dict(result.meta, start=window.start, end=window.end, hard_cut=window.hard_cut))
    main, side = review(doc["content"], anchors, reproduce(doc, [], True))
    states = {r["final_status"] for r in logs}
    if len(windows) == 1:
        meta = dict(result.meta)
    else:
        status = (
            "incomplete"
            if states - {"ok", "recovered"}
            else ("recovered" if "recovered" in states else "ok")
        )
        meta = dict(
            document_id=doc["doc_id"],
            model=model,
            scene=doc["scene"],
            status="missing" if states == {"missing"} else "windowed",
            final_status=status,
        )
    return dict(
        meta,
        main=main,
        editorial=side,
        content_sha256=doc["content_sha256"],
        windows=logs,
        needs_review=bool(states - {"ok", "recovered"}) or any(w.hard_cut for w in windows),
    )


def review_file(path, model, send):
    require(path.suffix.lower() == ".jsonl", "需使用 JSONL")
    docs = []
    for i, row in enumerate(rows(path), 1):
        text = row["text"]
        require(type(text) is str and text.strip(), "原文不能为空")
        require(row["scene"] in {"行业研报", "个股研报"}, "场景应为行业研报或个股研报")
        doc = dict(
            doc_id="user-" + str(i) + "-" + sha(text)[:12],
            content=text,
            scene=row["scene"],
            content_sha256=sha(text),
        )
        for i, window in enumerate(plan(doc), 1):
            payload(model, focused(window.doc(doc, i)), 32768)
        docs.append(doc)
    require(docs, "没有可读原文")
    init()
    cache = {r["fingerprint"]: r for r in records()}
    getter = lookup(cache, send)
    results = []
    for doc in docs:
        result = analyze(doc, model, getter, "manual", partial=True)
        if not send and result["status"] == "missing":
            result["final_status"] = "offline_rules_only"
        results.append(result)
    kind = "api" if send else "offline"
    target = OUT.parent / "分块验证" / "manual" / f"{sha(path)[:12]}-{model}-{kind}.jsonl"
    write(target, results)
    print("模型", MODELS[model], "在线请求已授权" if send else "仅本地，复用缓存或输出离线规则")
    print(target, "篇数", len(results), "模型未完成", sum(x["needs_review"] for x in results))
    return results


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--input", type=Path, required=True)
    cli.add_argument("--model", choices=MODELS, default="qwen", help="全文批处理默认 qwen")
    cli.add_argument("--send", action="store_true", help="向选定官方接口发送输入中的原文")
    args = cli.parse_args()
    review_file(args.input, args.model, args.send)


if __name__ == "__main__":
    main()
