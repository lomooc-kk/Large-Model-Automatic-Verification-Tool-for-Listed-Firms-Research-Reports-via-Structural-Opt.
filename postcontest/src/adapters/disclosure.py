"""核验来源、公告版本和 PDF 页内锚点。"""

from functools import lru_cache
from core import DATA, RAW, D, load, sha
from core import clean


@lru_cache(120)
def page(file, n):
    import fitz

    with fitz.open(file) as doc:
        return clean(doc[n - 1].get_text()) if 1 <= n <= len(doc) else ""


@lru_cache(32)
def trusted(file, digest, issued, ticker, company, url):
    return (
        any(
            (s["file"], s["pdf_sha256"], s["issued"], s["ticker"], s["company"], s["url"])
            == (file, digest, issued, ticker, company, url)
            for s in load(DATA / "sources.lock.json")
            if s["type"] in ("notice", "filing")
        )
        and (RAW / file).is_file()
        and sha(RAW / file) == digest
    )


def original_ok(e):
    if not trusted(e["file"], e["pdf_sha256"], e["issued"], e["ticker"], e["company"], e["url"]):
        return False
    anchor = e["row_anchor"]
    if not anchor or anchor not in page(RAW / e["file"], e["page"]).replace(",", ""):
        return False
    if "current" in e:
        if e["current"] not in anchor or e["prior"] not in anchor:
            return False
        if e["kind"] == "yoy":
            if e.get("calculation") == "原表同比":
                return anchor.endswith(e["value"] + "%")
            x, y = D(e["current"]), D(e["prior"])
            return y > 0 and (x - y) * 100 / y == D(e["value"])
        return e["value"] == e["current"] and e["unit"] == e["original_unit"]
    return e["value"] in anchor
