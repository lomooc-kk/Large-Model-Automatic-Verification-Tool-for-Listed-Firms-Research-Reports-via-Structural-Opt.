"""单家公司业绩段核查。"""

from datetime import date
from core import READY, OUT, DATA, load, rows, write, require, sha, clean


def check_file(file):
    """核对另行提供的单公司业绩段，只查已登记的披露，不访问外部接口。"""
    from evidence import Index
    from engine.passages import extract_scoped, restore_copy
    from detect import detect
    from repair import suggest
    from recheck import recheck

    index = Index(rows(READY / "disclosures.jsonl"))
    known = {
        x["ticker"]: x["company"] for x in load(DATA / "sources.lock.json") if x["type"] == "filing"
    }
    results = []
    for i, row in enumerate(rows(file), 1):
        ticker = row["ticker"]
        date.fromisoformat(row["as_of"])
        text = clean(row["text"])
        require(text and len(ticker) == 6 and ticker.isdigit(), "请提供六位字符串代码和业绩段")
        name = known.get(ticker, "无匹配公司")
        if ticker not in known or row.get("company", name) != name:
            results.append({"line": i, "status": "待核", "reason": "缺少发行人或代码与公司不符"})
            continue
        p = dict(
            report_id=f"input-{i}",
            ticker=ticker,
            company=name,
            as_of=row["as_of"],
            text=row["text"],
            url=file.name,
            pdf_sha256=sha(row["text"]),
            page=1,
            page_offset=0,
        )
        try:
            claims = extract_scoped(p)
        except ValueError as error:
            results.append({"line": i, "status": "待核", "reason": str(error)})
            continue
        if not claims:
            results.append({"line": i, "status": "待核", "reason": "没有明确期间或已支持的指标"})
        for c in claims:
            d = detect(c, index)
            proposal = suggest(c, d, index)
            check = recheck(c, proposal, index)
            require(not proposal["target"] or check["verified"], "复检失败")
            results.append(
                {
                    "line": i,
                    "claim": c,
                    "detection": d,
                    "suggestion": proposal,
                    "recheck": check,
                    "raw_copy": restore_copy(c, proposal, row["text"]) if check["verified"] else None,
                }
            )
    target = OUT / "分块验证" / "manual" / (sha(file)[:16] + ".jsonl")
    write(target, results)
    print(target)
    return dict(records=len(results))
