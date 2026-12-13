"""核查数据契约。以文件所在位置定位，不依赖当前工作目录。"""

import hashlib
import json
import re
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parent
DATA = HERE / "data"
RAW = DATA / "raw"
READY = DATA / "ready"
OUT = HERE / "results"
FINAL = ROOT
SCALE = {
    "元": 1,
    "千元": 1000,
    "万元": 10000,
    "百万元": 1000000,
    "亿": 100000000,
    "亿元": 100000000,
    "万亿元": 10**12,
    "%": 1,
    "户": 1,
    "万户": 10000,
    "台": 1,
    "吨": 1000,
    "万吨": 10**7,
    "千克": 1,
    "万平方米": 10000,
    "元/股": 1,
}
DIMENSION = {u: "货币" for u in SCALE}
DIMENSION.update(
    {
        "%": "比率",
        "户": "客户数",
        "万户": "客户数",
        "台": "台数",
        "吨": "质量",
        "万吨": "质量",
        "千克": "质量",
        "万平方米": "面积",
        "元/股": "每股收益",
    }
)
YES, NO, WAIT = "一致", "冲突", "待核"
METRICS = ("营业收入", "归母净利润", "扣非归母净利润", "营业总收入")


def sha(blob):
    if isinstance(blob, Path):
        blob = blob.read_bytes()
    if isinstance(blob, str):
        blob = blob.encode()
    return hashlib.sha256(blob).hexdigest()


def clean(text):
    return re.sub(r"\s+", "", text).replace("，", ",")


def load(file):
    return json.loads(file.read_text(encoding="utf-8-sig"))


def lines(file):
    return [s for s in file.read_text(encoding="utf-8-sig").splitlines() if s.strip()]


def rows(file):
    return [json.loads(s) for s in lines(file)]


def write(file, data):
    file.parent.mkdir(exist_ok=True, parents=True)
    if file.suffix == ".jsonl":
        text = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in data)
    elif file.suffix == ".json":
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    else:
        text = data
    tmp = file.with_suffix(file.suffix + ".tmp")
    tmp.write_bytes(text.encode("utf-8"))
    tmp.replace(file)


def require(test, why):
    if not test:
        raise ValueError(why)


def url(key):
    return "https://static.cninfo.com.cn/finalpage/" + key + ".PDF"


def fmt(value, precision):
    return format(D(value).quantize(D(1).scaleb(-precision), rounding=ROUND_HALF_UP), "f")


def decimals(value):
    return len(value.partition(".")[2])


def match_key(item):
    return tuple(item[k] for k in ("ticker", "period", "scope", "metric", "kind"))


def claim(identity, evidence_key, text, start, end, number, unit, as_of, **extra):
    require(0 <= start < end <= len(text), identity)
    return {
        **dict(zip(("ticker", "period", "scope", "metric", "kind"), evidence_key)),
        "id": identity,
        "text": text,
        "text_sha256": sha(text),
        "start": start,
        "end": end,
        "token": text[start:end],
        "value": number,
        "unit": unit,
        "as_of": as_of,
        "mode": "actual",
        **extra,
    }
