"""独立补充样本。按文件哈希回查同一更正公告的前后两页，题面与评测键分开。"""

import csv
from datetime import date
from functools import lru_cache
import re


from core import DATA, OUT, load, rows, write, require, sha
from engine.notice import NoticeIndex

FOLDER = DATA / "supplement"
READY = OUT / "supplement"


def index():
    for name, digest in load(READY / "inputs.lock.json").items():
        require(sha(DATA.parent / name) == digest, "补充样本发生变化 " + name)
    sources = {x["id"]: x for x in load(FOLDER / "sources.lock.json")}

    @lru_cache(None)
    def page(doc_id, n, expected):
        file = FOLDER / "raw" / (doc_id + ".pdf")
        if not file.is_file() or sha(file) != expected:
            return ""
        import fitz

        with fitz.open(file) as doc:
            return re.sub(r"\s+", "", doc[n - 1].get_text()) if 1 <= n <= len(doc) else ""

    def verify(e):
        doc = sources.get(e["notice"])
        if not doc or any(doc[k] != e[k] for k in ("url", "ticker", "issued")):
            return False
        if e["pdf_sha256"] != doc["sha256"] or e["offset"] < 0 or not e["text"]:
            return False
        text = page(e["notice"], e["page"], e["pdf_sha256"])
        return text.startswith(e["text"], e["offset"])

    return NoticeIndex(rows(READY / "evidence.jsonl"), verify)


def build():
    documents = {r["id"]: r for r in load(FOLDER / "sources.lock.json")}
    previous = {r["ticker"] for r in load(DATA / "sources.lock.json")}
    require(previous.isdisjoint(r["ticker"] for r in documents.values()), "新增公司与既有样本重叠")

    @lru_cache(None)
    def pages(doc_id):
        record = documents[doc_id]
        original = FOLDER / "raw" / (doc_id + ".pdf")
        require(sha(original) == record["sha256"], "公告版本不匹配 " + doc_id)
        date.fromisoformat(record["issued"])
        require(record["url"].endswith(f"/{record['issued']}/{doc_id}.PDF"), "来源与日期不符")
        import fitz

        with fitz.open(original) as pdf:
            result = [re.sub(r"\s+", "", page.get_text()) for page in pdf]
        require(record["ticker"] in result[0], "证券代码不符 " + doc_id)
        return result

    seen = set()
    evidence, questions, reference, audit = [], [], [], []
    with (FOLDER / "pairs.psv").open(encoding="utf8", newline="") as src:
        for row in csv.DictReader(src, delimiter="|"):
            doc_id = row["公告编号"]
            d = documents[doc_id]
            key = (d["ticker"], doc_id, row["项目"])
            require(key not in seen, "重复记录 " + str(key))
            seen.add(key)
            page1, page2 = (int(row[k]) for k in ("原页", "更正页"))
            original, corrected = [row["前缀"] + row[k] + row["后缀"] for k in ("原字段", "更正字段")]
            doc = pages(doc_id)
            require(1 <= page1 <= page2 <= len(doc) and original != corrected, str(key))
            a = doc[page1 - 1].index(original)
            # 旧稿/新稿重复出现在报告摘要或正文时，只取选定原页之后最近的“更正后”区段。
            joined = "".join(doc[page1 - 1 : page2])
            boundary = re.search("更正后|现更正为", joined[a + len(original) :])
            require(boundary, "没有更正分界 " + str(key))
            split = a + len(original) + boundary.end()
            b = doc[page2 - 1].index(corrected, max(0, split - (len(joined) - len(doc[page2 - 1]))))
            require(
                "更正前" in "".join(doc[: page1 - 1]) + doc[page1 - 1][:a]
                or "原公告内容" in doc[page1 - 1][:a],
                "未发现原文标记 " + str(key),
            )
            eid = sha("|".join(key))[:20]
            context = dict(ticker=d["ticker"], notice=doc_id, field=row["项目"])
            evidence.append(
                dict(
                    context,
                    eid=eid,
                    issued=d["issued"],
                    text=corrected,
                    pdf_sha256=d["sha256"],
                    url=d["url"],
                    page=page2,
                    offset=b,
                )
            )
            for text in (original, corrected):
                qid = sha(eid + "|" + text)[:20]
                questions.append(dict(context, id=qid, text=text, as_of=d["issued"]))
                reference.append(
                    dict(
                        id=qid,
                        category=row["类别"],
                        expected="冲突" if text == original else "一致",
                        corrected=corrected if text == original else None,
                    )
                )
            audit.append(
                dict(
                    证券="证券" + d["ticker"],
                    公司=d["company"],
                    公告日=d["issued"],
                    项目=row["项目"],
                    类别=row["类别"],
                    更正前=row["原字段"],
                    更正后=row["更正字段"],
                    原页=page1,
                    原偏移=a,
                    更正页=page2,
                    更正偏移=b,
                    链接=d["url"],
                    证据=eid,
                )
            )
    require(
        len(seen) == len(evidence) and len({r["id"] for r in questions}) == len(questions), "重复键"
    )
    require({e["notice"] for e in evidence} == set(documents), "存在无样本公告")
    write(READY / "claims.jsonl", sorted(questions, key=lambda r: r["id"]))
    write(READY / "evidence.jsonl", evidence)
    write(READY / "reference.jsonl", reference)
    write(
        READY / "inputs.lock.json",
        {
            str(f.relative_to(DATA.parent).as_posix()): sha(f)
            for f in (
                FOLDER / "sources.lock.json",
                FOLDER / "pairs.psv",
                READY / "claims.jsonl",
                READY / "evidence.jsonl",
            )
        },
    )
    return audit
