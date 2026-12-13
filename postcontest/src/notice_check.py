"""针对已指定的更正公告字段核对。只读公告及原文，不加载评分参考。"""

from datetime import date
from core import rows, sha, write, OUT, require, WAIT
from engine import notice
from adapters.supplement import index, READY


def check_file(path):
    checker = index()
    known = {(*notice.key(c), c["text"]) for c in rows(READY / "claims.jsonl")}
    output = []
    for i, row in enumerate(rows(path), 1):
        issue = (*notice.key(row), row["text"])
        date.fromisoformat(row["as_of"])
        require(all(isinstance(k, str) and k.strip() for k in issue), "缺少公司、公告、项目或原文")
        c = dict(row, id=f"notice-{i}")
        if issue not in known:
            output.append(dict(line=i, status=WAIT, reason="项目或片段尚未对齐原页", preview=None))
            continue
        d = notice.detect(c, checker)
        p = notice.propose(c, d, checker)
        ok = notice.recheck(c, p, checker)
        require(not p["preview"] or ok, "复检失败")
        evidence, _ = checker.lookup(c)
        source = {k: evidence[k] for k in ("url", "page", "pdf_sha256", "offset")} if evidence else None
        output.append(
            dict(
                line=i,
                status=d["status"],
                reason=d["reason"],
                source=source,
                proposal=p,
                verified=ok,
                preview=p["preview"] if ok else None,
            )
        )
    require(output, "没有可读记录")
    target = OUT / "分块验证/manual" / ("notice-" + sha(path)[:16] + ".jsonl")
    write(target, output)
    print(target)
    return dict(records=len(output), copies=sum(bool(r["preview"]) for r in output))
