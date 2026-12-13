"""只读固定的公开公告清单。可选下载与本地原件导入都必须通过 SHA-256 核对。"""

import hashlib
import http.client
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

from core import DATA, READY, load, require, sha


def sources():
    for doc in load(DATA / "sources.lock.json"):
        require(re.fullmatch(r"[0-9]{6}_\d{4}(?:Q1|FY|H1)\.pdf", doc["file"]), "报告文件名不符")
        yield Path("raw") / doc["file"], doc["url"], doc["pdf_sha256"]
    for doc in load(DATA / "supplement/sources.lock.json"):
        require(re.fullmatch(r"\d+", doc["id"]), "公告编号异常")
        yield Path("supplement/raw") / (doc["id"] + ".pdf"), doc["url"], doc["sha256"]


def retrieve(url):
    parts = urlsplit(url)
    require(
        parts.scheme == "https"
        and parts.netloc == "static.cninfo.com.cn"
        and not parts.query
        and not parts.fragment
        and re.fullmatch(r"/finalpage/\d{4}-\d{2}-\d{2}/\d+\.PDF", parts.path),
        "非清单内的巨潮公告地址",
    )
    client = http.client.HTTPSConnection(parts.netloc, timeout=50)
    try:
        client.request("GET", parts.path, headers={"User-Agent": "research-report-review/1.0"})
        response = client.getresponse()
        require(response.status == 200, f"{url} HTTP {response.status}")
        data = response.read(40_000_000)
        require(data.startswith(b"%PDF") and len(data) < 40_000_000, "无效或过大的 PDF")
        return data
    finally:
        client.close()
        time.sleep(0.6)


def prepare(local=None):
    count = 0
    for name, url, expected in sources():
        path = DATA / name
        if path.exists():
            require(sha(path) == expected, "已有文件版本不符，保留原件 " + str(path))
        else:
            content = (local / name).read_bytes() if local else retrieve(url)
            require(hashlib.sha256(content).hexdigest() == expected, "哈希不符 " + url)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as f:
                f.write(content)
        count += 1
    print("已核验公告原件", count)


def verify_inputs():
    for rel, expected in load(DATA / "inputs.lock.json").items():
        require(sha(DATA / rel) == expected, "输入文件版本已变化 " + rel)
    require(READY.is_dir(), "缺少公开证据表")


def require_pdfs():
    for name, _, expected in sources():
        path = DATA / name
        require(path.is_file() and sha(path) == expected, "请先准备并核验原件 " + str(name))
