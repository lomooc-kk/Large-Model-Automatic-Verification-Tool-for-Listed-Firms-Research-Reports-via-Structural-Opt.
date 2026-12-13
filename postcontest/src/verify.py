"""从匿名逐篇计数重算微平均 F1。评测时不读取报告全文、模型密钥或本机账本。"""

from collections import Counter, defaultdict
import csv

from core import HERE, load, require

SNAP = HERE / "snapshot"


def read_csv(filename):
    with (SNAP / filename).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def collect(rows, n):
    groups = defaultdict(dict)
    sizes = {}
    for r in rows:
        key = (r.get("model", "历史"), r["stage"])
        doc = r["id"]
        counts = tuple(int(r[k]) for k in ("tp", "fp", "fn"))
        require(min(counts) >= 0 and doc not in groups[key], f"计数无效或文档重复 {doc}")
        total = counts[0] + counts[2]
        require(sizes.setdefault(doc, total) == total, f"同文参考数变化 {doc}")
        groups[key][doc] = counts
    require(len(sizes) == n and all(set(g) == set(sizes) for g in groups.values()), "同组文档未对齐")
    return groups


def show(key, group):
    tp, fp, fn = (sum(values) for values in zip(*group.values()))
    score = 2 * tp / (2 * tp + fp + fn)
    print(*key, len(group), "篇", "命中", tp, "误报", fp, "漏检", fn, f"F1 {score:.2%}")
    return tp, fp, fn


def verify():
    rows = read_csv("reports442.csv")
    archive = collect(rows, 442)
    models = collect(read_csv("models80.csv"), 80)
    require(set(archive) == {("历史", s) for s in ("比赛", "PR16", "本次")}, "缺少历史阶段")
    require(
        set(models)
        == {(m, s) for m in ("ds", "glm", "qwen") for s in ("PR全栏", "默认全栏", "严格去重后全栏")},
        "模型或阶段缺失",
    )
    held = {r["id"] for r in rows if r["group"] == "批次外"}
    require(len(held) == 342 and sum(r["group"] == "批次外" for r in rows) == 342 * 3, "分组异常")
    reference = archive["历史", "比赛"]
    for key, group in archive.items():
        show(key, group)
    for key, group in archive.items():
        show(("批次外", key[1]), {i: group[i] for i in held})
    for key, group in models.items():
        require(not held.intersection(group), "分组重叠")
        for i, (tp, _, fn) in group.items():
            require(tp + fn == reference[i][0] + reference[i][2], "子集的参考数不一致")
        show(key, group)
    expected = load(SNAP / "summary.json")
    scope = read_csv("scope.csv")
    require(len(scope) == 75, "缺少期间或口径测试段")
    for key in ("旧整段相符", "新整段相符", "旧不当建议", "新不当建议"):
        require(sum(int(r[key]) for r in scope) == expected["数值构造"][key], key)
    corrections = read_csv("corrections.csv")
    require(len(corrections) == len({r["证据"] for r in corrections}) == 65, "更正对数量异常")
    require(
        len({r["证券"] for r in corrections}) == 29 and len({r["链接"] for r in corrections}) == 30,
        "更正公告覆盖范围变化",
    )
    require(Counter(r["类别"] for r in corrections) == expected["新公告"]["类型"], "更正分类发生变化")
    controls = read_csv("text_controls.csv")
    for name, scores in expected["文本构造"].items():
        sample = [r for r in controls if r["类别"] == name]
        for truth, metric in (("1", "命中"), ("0", "误报")):
            group = [r for r in sample if r["应检出"] == truth]
            require(len(group) == scores["对数"], name)
            for version, column in (("旧", "原规则"), ("新", "新规则")):
                require(sum(int(r[column]) for r in group) == scores[version + metric], name + metric)
    print("逐篇计数、公告目录和构造对照已核对。要复核原文请运行 blocks。")
