"""只读第二轮核查点和已保存的四组判定。无需下载 PDF，也不调用模型。"""

from collections import Counter
import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path

DIR = Path(__file__).resolve().parent
STAGES = ("原流程", "新抽取", "完整专项", "增强复核")
SPLITS = ("开发", "专项检验", "留出", "新专项", "新留出")
FINANCIAL = {"数值", "单位", "期间", "口径"}
TEXT = {"冗余", "符号", "缺失", "术语", "年份书写"}
REVIEW = {"边界", "复核", "基期"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(name):
    return json.loads((DIR / name).read_text(encoding="utf-8"))


def table(name):
    with (DIR / name).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def index(items, key):
    mapped = {x[key]: x for x in items}
    require(len(mapped) == len(items) and all(mapped), f"{key} 重复或为空")
    return mapped


def verify_files():
    lock = read("manifest.json")
    for root, files in ((DIR, lock["sha256"]), (DIR.parent / "src/engine", lock["engine_sha256"])):
        for name, digest in files.items():
            require(Path(name).name == name, "清单必须使用文件名")
            data = (root / name).read_bytes().replace(b"\r\n", b"\n")
            require(hashlib.sha256(data).hexdigest() == digest, f"快照不符 {name}")
    require(lock["code_locked_utc"] < lock["labels_locked_utc"] < lock["snapshot_utc"], "登记顺序异常")


def verify_derived(evidence):
    # 此批只有一组二季度派生数，组件顺序为本年半年、一季度、上年半年、一季度。
    for row in evidence.values():
        if not row["formula"]:
            continue
        parts = [evidence[k] for k in row["components"].split("|")]
        require(row["annotation_only"] == "1" and all(x["unit"] == "元" for x in parts), row["eid"])
        a, b, c, d = [Decimal(x["value"]) for x in parts]
        value = a - b if row["kind"] == "amount" else ((a - b) / (c - d) - 1) * 100
        require(value == Decimal(row["value"]), "派生数不一致 " + row["eid"])


def assemble():
    reports = index(table("reports.csv"), "report_id")
    filings = index(table("filings.csv"), "source")
    evidence = index(table("evidence.csv"), "eid")
    verify_derived(evidence)
    for item in evidence.values():
        require(item["source"] in filings, item["eid"])
    for doc in reports.values():
        for key in doc["sources"].split("|"):
            f = filings[key]
            require(f["ticker"] == doc["ticker"] and f["date"] <= doc["date"], key)

    def check_ref(doc, eid, *, gold=False):
        if eid:
            e = evidence[eid]
            require(e["source"] in doc["sources"].split("|"), f"来源错配 {eid}")
            require(gold or e["annotation_only"] == "0", f"使用了标注专用证据 {eid}")

    labels = (DIR / "cases.jsonl").read_text(encoding="utf-8").splitlines()
    cases = index([json.loads(line) for line in labels], "id")
    owners, locations, scored, groups = {}, set(), set(), {}
    for key, a in cases.items():
        doc = reports[a["report_id"]]
        require(a["tag"] in FINANCIAL | TEXT | REVIEW | {"正确"} and a["split"] in SPLITS, key)
        require(doc["ticker"] == a["ticker"] and int(doc["page"]) == a["page"], key)
        require(owners.setdefault(a["ticker"], a["split"]) == a["split"], f"公司跨组 {key}")
        pos = (a["report_id"], a["page"], a["start"], a["end"])
        require(pos not in locations and a["end"] - a["start"] == len(a["token"]) > 0, key)
        locations.add(pos)
        if a["tag"] in FINANCIAL:
            require(a["eid"], f"财报差异缺少证据 {key}")
        check_ref(doc, a.get("eid"), gold=True)
        groups[key] = {"label": a}
    require(set(reports) == {a["report_id"] for a in cases.values()}, "研报索引不匹配")
    for v in table("predictions.csv"):
        key, stage = v["id"], v["stage"]
        g = groups[key]
        a = g["label"]
        doc = reports[a["report_id"]]
        require(stage in STAGES and stage not in g, f"流程重复 {key} {stage}")
        require(v["status"] in {"未提取", "待核", "一致", "冲突"}, key)
        check_ref(doc, v["eid"])
        check_ref(doc, v["alternative"])
        require(v["preview"] in ("0", "1"), key)
        if v["preview"] == "1":
            require(v["status"] == "冲突" and v["category"] in {"数值", "单位"}
                    and v["old"] and v["new"] and v["eid"] and v["old"] != v["new"], key)
        else:
            require(not v["old"] and not v["new"], key)
        if stage == "增强复核" and v["status"] == "冲突":
            scored.add((a["report_id"], a["page"], a["start"], a["end"]))
        g[stage] = v
    require(all(set(STAGES) <= g.keys() for g in groups.values()), "判定缺失")
    queue = table("review_queue.csv")
    pending = set()
    for w in queue:
        doc = reports[w["report_id"]]
        check_ref(doc, w["eid"])
        pos = (w["report_id"], int(w["page"]), int(w["start"]), int(w["end"]))
        require(pos not in scored | pending and w["page"] == doc["page"], f"警报重复 {pos}")
        pending.add(pos)
    require(len(pending) == 125, "未标警报数变化")
    return list(groups.values())


def evaluate(rows):
    result = {}
    for split in ("全部", *SPLITS):
        group = [g for g in rows if split == "全部" or g["label"]["split"] == split]

        def subset(tags):
            return [g for g in group if g["label"]["tag"] in tags]

        def distinct(items, key):
            return len({g["label"][key] for g in items})

        errors, controls = subset(FINANCIAL), subset({"正确"})
        typos, review = subset(TEXT), subset(REVIEW)
        stats = dict(核查点=len(group), 公司=distinct(group, "ticker"), 研报=distinct(group, "report_id"),
                     财报对照错例=len(errors), 涉及研报=distinct(errors, "report_id"), 涉及公司=distinct(errors, "ticker"),
                     正确对照=len(controls), 文字瑕疵=len(typos), 复核项=len(review),
                     分类=dict(Counter(g["label"]["tag"] for g in group)), 流程={})
        for stage in STAGES:
            def count(items, status="冲突"):
                return sum(g[stage]["status"] == status for g in items)

            def typed(items):
                if stage in STAGES[:2]:
                    return None
                return sum(g[stage]["status"] == "冲突" and g[stage]["category"] == g["label"]["tag"]
                           for g in items)

            detail = {}
            for tag in sorted(FINANCIAL | TEXT):
                part = subset({tag})
                if part:
                    detail[tag] = dict(样本=len(part), 公司=distinct(part, "ticker"), 研报=distinct(part, "report_id"),
                                       定位冲突=count(part), 分型正确=typed(part))
            stats["流程"][stage] = dict(
                检出=count(errors), 分型正确=typed(errors), 漏提取=count(errors, "未提取"),
                待核=count(errors, "待核"), 错判一致=count(errors, "一致"),
                正确项误报=count(controls), 正确项确认=count(controls, "一致"),
                正确项待核=count(controls, "待核"), 正确项漏提取=count(controls, "未提取"),
                复核项强判错误=count(review), 文字检出=count(typos),
                基期复核=sum(g[stage]["category"] == "基期" for g in subset({"基期"})),
                报告命中=distinct([g for g in errors if g[stage]["status"] == "冲突"], "report_id"),
                严格判定正确=count(errors) + count(controls, "一致"), 严格判定总数=len(errors) + len(controls),
                可复检候选=sum(int(g[stage]["preview"]) for g in group),
                正确或复核项出改写=sum(int(g[stage]["preview"]) for g in controls + review),
                分类明细=detail)
        result[split] = stats
    return result


def audit():
    verify_files()
    result = evaluate(assemble())
    expected = read("summary.json")
    for split, stats in result.items():
        require(stats == expected[split], f"{split} 复算与存档不符")
    require(result == expected, "分组不符")
    return result


if __name__ == "__main__":
    summary = audit()
    print("分组 | 流程 | 财报差异检出 | 正确项误报 | 正确项确认 | 修订候选")
    for name, group in summary.items():
        for step, s in group["流程"].items():
            print(name, step, f"{s['检出']}/{group['财报对照错例']}",
                  f"{s['正确项误报']}/{group['正确对照']}", f"{s['正确项确认']}/{group['正确对照']}",
                  s["可复检候选"], sep=" | ")
    print("623 个核查点逐项复算通过。另有 125 个警报待复核，不计分。")
