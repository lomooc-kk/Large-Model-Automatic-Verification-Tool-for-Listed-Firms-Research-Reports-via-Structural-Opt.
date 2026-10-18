"""Resume, authenticate by SHA256, and install the pinned finance CPT data.

Only the two manifest-listed data files are extracted; release code is never run.
Usage: python tools/install_finance_cpt_release.py [--workers 8]
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import shutil
import time
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "corpora/finance_zh_cpt_kit"
CACHE = ROOT / "data/downloads"
NAME = "finance_zh_corpus_cpt_kit.zip"
URL = "https://github.com/lomooc-kk/Large-Model-Automatic-Verification-Tool-for-Listed-Firms-Research-Reports-via-Structural-Opt./releases/download/finance-corpus-cpt-v1/" + NAME
SIZE = 1200466158
SHA256 = "d5060f73869ff84e5c0f6b87b80f760b41d718c6c5ba135eb0237e1677100513"
PART_SIZE = 32 * 1024 * 1024


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def download_part(number):
    start = number * PART_SIZE
    end = min(SIZE, start + PART_SIZE) - 1
    length = end - start + 1
    path = CACHE / (NAME + f".part-{number:03d}")
    for attempt in range(6):
        have = path.stat().st_size if path.exists() else 0
        if have == length:
            return path
        if have > length:
            raise ValueError(f"Oversize cached part: {path.name}")
        try:
            request = urllib.request.Request(URL, headers={
                "Range": f"bytes={start + have}-{end}",
                "User-Agent": "finance-cpt-project-installer",
                "Accept-Encoding": "identity",
            })
            with urllib.request.urlopen(request, timeout=60) as response:
                expected = f"bytes {start + have}-{end}/{SIZE}"
                if response.status != 206 or response.headers.get("Content-Range") != expected:
                    raise ValueError("Server did not honor the exact requested byte range")
                with path.open("ab") as output:
                    remaining = length - have
                    while remaining:
                        block = response.read(min(1024 * 1024, remaining))
                        if not block:
                            raise EOFError("Download ended early")
                        output.write(block)
                        remaining -= len(block)
            return path
        except (OSError, EOFError) as exc:
            print(f"Retry part {number}: {type(exc).__name__}", flush=True)
            if attempt == 5:
                raise RuntimeError(f"Part {number} failed; rerun to resume") from None
            time.sleep(min(2 ** attempt, 15))
    raise RuntimeError("unreachable")


def install(workers):
    CACHE.mkdir(parents=True, exist_ok=True)
    archive = CACHE / NAME
    if not archive.exists() or archive.stat().st_size != SIZE:
        count = (SIZE + PART_SIZE - 1) // PART_SIZE
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            pending = {pool.submit(download_part, i) for i in range(count)}
            while pending:
                done, pending = concurrent.futures.wait(pending, timeout=15,
                    return_when=concurrent.futures.FIRST_EXCEPTION)
                for future in done:
                    future.result()
                size = sum(p.stat().st_size for p in CACHE.glob(NAME + ".part-*"))
                print(f"Downloaded {size:,}/{SIZE:,} bytes ({size / SIZE:.1%})", flush=True)
        assembling = CACHE / (NAME + ".assembling")
        with assembling.open("wb") as output:
            for number in range(count):
                with (CACHE / (NAME + f".part-{number:03d}")).open("rb") as source:
                    shutil.copyfileobj(source, output, 1024 * 1024)
        if assembling.stat().st_size != SIZE or digest(assembling) != SHA256:
            raise ValueError("Release ZIP hash mismatch; installation aborted")
        assembling.replace(archive)
    if digest(archive) != SHA256:
        raise ValueError("Release ZIP hash mismatch; installation aborted")
    print("Release ZIP SHA256 verified", flush=True)
    manifest = json.loads((KIT / "MANIFEST.json").read_text(encoding="utf-8"))
    installed = {}
    with zipfile.ZipFile(archive) as bundle:
        for split in ("train", "val"):
            relative = f"data/finance_zh.{split}.jsonl.gz"
            meta = manifest["files"][relative]
            matches = [entry for entry in bundle.infolist()
                       if entry.filename == relative or entry.filename.endswith("/" + relative)]
            if len(matches) != 1 or matches[0].file_size != meta["bytes"]:
                raise ValueError(f"Missing, ambiguous or wrong-size archive member: {relative}")
            destination = KIT / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists():
                if digest(destination) != meta["sha256"]:
                    raise ValueError(f"Existing data differs; preserved: {relative}")
            else:
                temporary = destination.with_suffix(destination.suffix + ".installing")
                with bundle.open(matches[0]) as source, temporary.open("wb") as output:
                    shutil.copyfileobj(source, output, 1024 * 1024)
                if digest(temporary) != meta["sha256"]:
                    raise ValueError(f"Data hash mismatch: {relative}")
                temporary.replace(destination)
            installed[relative] = {"sha256": meta["sha256"], "bytes": meta["bytes"]}
            print(f"Installed and verified {relative}", flush=True)
    receipt = {"release": "finance-corpus-cpt-v1", "url": URL,
               "archive_sha256": SHA256, "files": installed,
               "toolkit_commit": "d822563", "training_executed": False,
               "openviking_full_corpus_indexed": False}
    (KIT / "data/installation.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(1, 9), default=8)
    install(parser.parse_args().workers)
