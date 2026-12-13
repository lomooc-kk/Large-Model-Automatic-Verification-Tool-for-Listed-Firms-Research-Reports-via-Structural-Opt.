"""离线核对公开计数、分项结果与处理样例。Python 3.10+，仅标准库。"""

from collections import defaultdict
import csv
from decimal import Decimal
import json
from pathlib import Path

from postprocess import prepare, screen

HERE = Path(__file__).resolve().parent
MODELS = {"ds": "deepseek-flash", "glm": "glm-5.3-flash", "qwen": "qwen3.8-flash"}


def read(name):
    with (HERE / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def check(value, context):
    if not value:
        raise ValueError(context)


def papers():
    by_group = defaultdict(dict)
    ids = {}
    for r in read("逐篇计数.csv"):
        key = r["题集"], r["模型"], r["处理阶段"]
        did = r["文档"]
        counts = tuple(int(r[k]) for k in ("TP", "FP", "FN"))
        check(did not in by_group[key] and min(counts) >= 0, key)
        by_group[key][did] = counts
    for (dataset, model, stage), docs in by_group.items():
        check(ids.setdefault(dataset, set(docs)) == set(docs), (dataset, stage))
    check(len(ids["原答复442"]) == 442 and len(ids["check"]) == 80 and len(ids["dev"]) == 20,
          "样本量")
    check(not ids["check"] & ids["dev"] and ids["check"] | ids["dev"] <= ids["原答复442"], "分组")
    for r in read("全文检错逐阶段.csv"):
        scope, model, stage = r["题集"], r["模型"], r["处理阶段"]
        dataset = "原答复442" if scope == "原答复80" else scope
        chosen = ids["check"] if scope == "原答复80" else ids[scope]
        docs = by_group[dataset, model, stage]
        tp, fp, fn = map(sum, zip(*(docs[i] for i in chosen)))
        check(len(chosen) == int(r["文档"]), scope)
        check((tp, fp, fn) == tuple(int(r[k]) for k in ("TP", "FP", "FN")), (scope, model, stage))
        scores = (100 * tp / (tp + fp), 100 * tp / (tp + fn), 200 * tp / (2 * tp + fp + fn))
        for name, value in zip(("精确率%", "召回率%", "F1%"), scores):
            check(abs(value - float(r[name])) <= 0.0051, (scope, model, stage, name))
        if (scope == "原答复442" and stage in ("决赛组合", "双栏全部")) or (
            scope == "check" and stage in ("恢复后全栏", "恢复后主栏")
        ):
            print(scope, model, stage, f"F1={scores[-1]:.2f}%")


def decisions():
    names = {"研报选句": "real", "公告更正对": "notice", "构造题": "stress", "给定位置纠错": "repair"}
    raw = read("分项判定.csv")
    check(len(raw) == 3 * (95 + 110 + 445 + 57), "分项样本数")
    for r in read("分项实测.csv"):
        group = [x for x in raw if x["模型"] == r["模型"] and x["任务"] == names[r["场景"]]]
        check(len(group) == len({x["序号"] for x in group}) == int(r["题数"]), r["场景"])
        for source, target in (("首轮", "首轮答对"), ("恢复后", "补查后答对")):
            check(sum(x[source] == x["参考"] for x in group) == int(r[target]), target)
        check(sum(int(x["本地查证或修订复检通过"]) for x in group)
              == int(r["本地判定正确或独立修订复检通过"]), "复检")
    paired = read("撤去行业证据.csv")
    stats = json.loads((HERE / "插件对照-结果.json").read_text(encoding="utf-8"))
    for m, model in MODELS.items():
        for key, label in (("行业", "行业声明"), ("同批对照", "同批财务对照")):
            group = [x for x in paired if x["范围"] == key and x["模型"] == model]
            s = stats[m][label]
            check(len(group) == len({x["序号"] for x in group}) == s["n"], label)
            for k, field in (("撤证后", "before_correct"), ("给证后", "after_correct")):
                check(sum(x[k] == x["参考"] for x in group) == s[field], (model, field))
            check(sum(x["撤证后"] != x["给证后"] for x in group) == s["changed"], label)


def snapshot():
    doc = {"content": "本期收入３５ 万元。附注见下页。"}
    item = {"error_type": "数值单位错误", "spans": [{"text": "收入35万元"}]}
    missing = {"error_type": "术语误用", "spans": [{"text": "引用不在原文中"}]}
    main, side = screen(doc["content"], prepare(doc, [item, item, missing]), [])
    check(len(main) == len(side) == 1 and not side[0]["spans"], "去重与保留未定位项")
    check(main[0]["anchors"][0]["text"] == "收入３５ 万元", "原句偏移")
    fees = read("调用与费用.csv")
    totals = [x for x in fees if x["范围（合计与明细勿叠加）"] == "全部实验"]
    check(len(totals) == 3 and sum(int(r["请求数"]) for r in totals) == 671, "调用数")
    amount = sum(Decimal(r["估算元"]) for r in totals)
    check(amount == Decimal("25.046327"), "估费")
    print(f"671 次请求，按用量估算 {amount:.2f} 元。公开数据核对通过。")


if __name__ == "__main__":
    papers()
    decisions()
    snapshot()
