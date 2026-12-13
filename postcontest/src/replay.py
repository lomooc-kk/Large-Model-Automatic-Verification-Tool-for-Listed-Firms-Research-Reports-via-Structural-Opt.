"""已公开的公告、回读和构造题单独复算。"""

import csv
import io
from collections import Counter
from datetime import date, timedelta

from adapters.competition import reproduce
from adapters.supplement import build, index, READY as EXTRA
from core import OUT, READY, WAIT, YES, NO, fmt, D, SCALE, rows, sha, require, write
from detect import detect
from engine import notice, signals
from engine.passages import extract_scoped
from engine.quotes import screen
from evidence import Index
from extract import extract
from recheck import recheck
from repair import suggest
from route import accept

DEST = OUT / "blocks"


def table(filename, data):
    buf = io.StringIO(newline="")
    out = csv.DictWriter(buf, fieldnames=list(data[0]), lineterminator="\n")
    out.writeheader()
    for row in data:
        out.writerow(
            {
                k: ("'" + v if isinstance(v, str) and v.startswith(("=", "@", "+", "-")) else v)
                for k, v in row.items()
            }
        )
    write(DEST / (filename + ".csv"), "\ufeff" + buf.getvalue())


def local_check(text):
    doc = dict(doc_id=sha(text)[:16], scene="个股研报", content=text)
    rules = reproduce(doc, [], True)
    return tuple(
        {x["error_type"] for x in a + b}
        for a, b in (screen(text, [], rules), signals.review(text, [], rules))
    )


def revisions():
    audit = build()
    table("公告更正原页", audit)
    checker = index()
    claims = rows(EXTRA / "claims.jsonl")
    outputs = []
    for c in claims:
        d = notice.detect(c, checker)
        p = notice.propose(c, d, checker)
        pre = dict(c, as_of=(date.fromisoformat(c["as_of"]) - timedelta(days=1)).isoformat())
        late = notice.detect(pre, checker)
        checked = notice.recheck(c, p, checker)
        require(not p["preview"] or checked, "变更未通过复检")
        old, new = local_check(c["text"])
        outputs.append(
            dict(
                id=c["id"],
                ticker=c["ticker"],
                field=c["field"],
                status=d["status"],
                eid=d["eid"],
                proposal=p,
                verified=checked,
                earlier=late["status"],
                baseline=sorted(old),
                signals=sorted(new),
            )
        )
    write(DEST / "公告核对.jsonl", outputs)
    # 检错、编辑和复检都落盘之后才装入参考。此处只评对齐好的字段，不评检索或整篇发现率。
    ref = {x["id"]: x for x in rows(EXTRA / "reference.jsonl")}
    stats = Counter()
    # 单独给定已知冲突的项目，纠错器只拿定位和原页索引，不接触参考替换值。
    corrections = []
    for c in claims:
        if ref[c["id"]]["expected"] != NO:
            continue
        e, _ = checker.lookup(c)
        fixed = dict(id=c["id"], original=sha(c["text"]), eid=e["eid"] if e else None, status=NO)
        patch = notice.propose(c, fixed, checker)
        passed = notice.recheck(c, patch, checker)
        correct = bool(passed and patch["preview"] == ref[c["id"]]["corrected"])
        stats["指定位置改对"] += int(correct)
        stats["指定位置拒改"] += int(not patch["preview"])
        stats["指定位置错误建议"] += int(bool(patch["preview"]) and not correct)
        corrections.append(dict(id=c["id"], proposal=patch, verified=passed, correct=correct))
    write(DEST / "公告指定位置纠错.jsonl", corrections)
    for r in outputs:
        label = ref[r["id"]]
        conflict = label["expected"] == NO
        stats["命中" if conflict else "正确保留"] += int(r["status"] == label["expected"])
        stats["晚到证据待核"] += int(r["earlier"] == WAIT)
        stats["副本"] += int(r["verified"])
        stats["错误副本"] += int(r["verified"] and label["corrected"] != r["proposal"]["preview"])
        stats["需人复核"] += int(conflict and not r["verified"])
        for code in ("baseline", "signals"):
            stats[code + ("原字段有提示" if conflict else "新字段有提示")] += int(bool(r[code]))
    return dict(
        公司=len({c["ticker"] for c in claims}),
        公告=len({c["notice"] for c in claims}),
        更正对=len(audit),
        类型=dict(Counter(r["类别"] for r in audit)),
        **stats,
    )


def text_controls():
    # 金额取独立披露，句式及扰动为人工构造，不混入真实更正数。
    glossary = [
        ("市盈率", "PE", "PB"),
        ("市净率", "PB", "PE"),
        ("净资产收益率", "ROE", "ROA"),
        ("每股收益", "EPS", "BVPS"),
        ("总资产收益率", "ROA", "ROE"),
    ]
    samples = []
    for f in rows(READY / "disclosures.jsonl"):
        if f["kind"] != "amount":
            continue
        value = fmt(D(f["value"]) * SCALE[f["unit"]] / SCALE["亿元"], 2)
        base = f"{f['company']}披露{f['period']}{f['metric']}为{value}亿元。"
        term, ok, wrong = glossary[len(samples) // 8 % len(glossary)]
        note = f"{f['company']}{f['period']}的{f['metric']}分析中列示{term}（{ok}）。"
        elements = f"{f['company']}{f['period']}披露了多项指标，例如{f['metric']}。"
        for typ, text, bad in [
            ("金融要素缺失", elements, elements.replace("例如" + f["metric"], "例如")),
            (
                "冗余语句",
                base.replace("披露", "披露信息显示，"),
                base.replace("披露", "披露信息显示披露信息显示，"),
            ),
            ("数值缺失", base, base.replace(value + "亿元", "亿元")),
            ("术语误用", note, note.replace("（" + ok + "）", "（" + wrong + "）")),
        ]:
            for expected, example in ((True, bad), (False, text)):
                before, after = local_check(example)
                samples.append(
                    dict(
                        类别=typ,
                        公司=f["company"],
                        来源字段=f["eid"],
                        构造句=example,
                        应检出=int(expected),
                        原规则=int(typ in before),
                        新规则=int(typ in after),
                    )
                )
    table("构造规则对照", samples)
    result = {}
    for typ in sorted({r["类别"] for r in samples}):
        group = [r for r in samples if r["类别"] == typ]
        result[typ] = dict(
            对数=len(group) // 2,
            旧命中=sum(x["应检出"] * x["原规则"] for x in group),
            新命中=sum(x["应检出"] * x["新规则"] for x in group),
            旧误报=sum((1 - x["应检出"]) * x["原规则"] for x in group),
            新误报=sum((1 - x["应检出"]) * x["新规则"] for x in group),
        )
    return result


def scope_checks():
    filings = rows(READY / "disclosures.jsonl")
    idx = Index(filings)
    samples = []
    for f in filings:
        if f["kind"] != "amount" or f["metric"] != "营业收入":
            continue
        value = fmt(D(f["value"]) * SCALE[f["unit"]] / SCALE["亿元"], 1)
        period = f["period"].replace("FY", "年全年")
        other = str(int(period[:4]) - 1) + period[4:]
        for name, text, expected in [
            (
                "实绩夹预测",
                f"{period}公司营业收入{value}亿元。预计{period}营业收入1亿元。",
                [YES, WAIT],
            ),
            ("本期与旧期", f"{period}公司营业收入{value}亿元，{other}公司营业收入1亿元。", [YES, WAIT]),
            ("分部", f"{period}海外业务收入1亿元。", [WAIT]),
            ("母公司", f"{period}母公司营业收入1亿元。", [WAIT]),
            ("错额", f"{period}合并营业收入1亿元。", [NO]),
        ]:
            passage = dict(
                report_id="dev",
                ticker=f["ticker"],
                company=f["company"],
                as_of=f["issued"],
                text=text,
                page=1,
                page_offset=0,
                url="control",
                pdf_sha256=sha(text),
            )
            row = dict(场景=name, 公司=f["company"], 构造句=text, 应判="|".join(expected))
            for method, fn in (("旧", extract), ("新", extract_scoped)):
                try:
                    items = fn(passage)
                except ValueError:
                    items = []
                states = []
                unsafe = 0
                for i, c in enumerate(items):
                    d = detect(c, idx)
                    p = suggest(c, d, idx)
                    if p.get("target"):
                        require(recheck(c, p, idx)["verified"], "无效副本")
                        unsafe += int(i >= len(expected) or expected[i] != NO)
                    states.append(d["status"])
                row[method + "判定"] = "|".join(states) or "未抽出"
                row[method + "整段相符"] = int(states == expected)
                row[method + "不当建议"] = unsafe
            samples.append(row)
    table("期间和口径构造对照", samples)
    return dict(
        构造段=len(samples),
        **{
            k: sum(x[k] for x in samples)
            for k in ("旧整段相符", "新整段相符", "旧不当建议", "新不当建议")
        },
    )


def trace():
    logs = rows(READY / "ov_queries.jsonl")
    pool = rows(READY / "industry_evidence.jsonl")
    tests = Counter()
    for e in pool:
        log = next(r for r in logs if r["ticker"] == e["ticker"] and r["period"] == e["period"])
        tests["原始回读通过"] += int(accept(log, e))
        # 只改变回读指向。原逻辑只要求非空 URI，无法拦截这类串户记录。
        bad = dict(
            log,
            reads=[
                dict(r, uri="viking://resources/research-reports/000000/document.md")
                for r in log["reads"]
            ],
        )
        tests["跨公司回读拦截"] += int(not accept(bad, e))
        tests["无回读拦截"] += int(not accept(dict(log, reads=[]), e))
        tests["未核验字段拦截"] += int(not accept(dict(log, verified=[]), e))
        tests["回退冒充拦截"] += int(not accept(dict(log, provider="local"), e))
        tests["错块回读拦截"] += int(
            not accept(dict(log, reads=[dict(r, block="wrong") for r in log["reads"]]), e)
        )
    return dict(条数=len(pool), **tests)
