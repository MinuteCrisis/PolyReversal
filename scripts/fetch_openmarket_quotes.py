"""Fetch a pinned, checksum-verified research-only OpenMarket quote slice."""
import argparse
import hashlib
import json
import re
import shutil
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

REPO = "gregyoung14/openmarket-btc-polymarket"
REV = "74502466d1a7cef56395bfd8d0b465fbebc849cf"


def fetch(days, workers, output):
    if not 1 <= days <= 52 or not 1 <= workers <= 6:
        raise ValueError("days must be 1–52 and workers 1–6")
    url = f"https://huggingface.co/api/datasets/{REPO}/revision/{REV}?blobs=true"
    with urllib.request.urlopen(url, timeout=60) as response:
        listing = json.load(response)
    files = [x for x in listing["siblings"] if x["rfilename"].startswith("full/polymarket_ticks_ms/")]
    dates = sorted({re.search(r"date=([^/]+)", x["rfilename"]).group(1) for x in files})[:days]
    files = [x for x in files if re.search(r"date=([^/]+)", x["rfilename"]).group(1) in dates]
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)

    def one(item):
        name = item["rfilename"]
        expected = item["lfs"]["sha256"]
        target = output / name.removeprefix("full/polymarket_ticks_ms/")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            with target.open("rb") as cached:
                valid = hashlib.file_digest(cached, "sha256").hexdigest() == expected
            if valid:
                return {"file": name, "sha256": expected, "bytes": target.stat().st_size}
        url = f"https://huggingface.co/datasets/{REPO}/resolve/{REV}/{name}"
        temporary = target.with_suffix(".part")
        for attempt in range(3):
            try:
                total = item["size"]
                offset = temporary.stat().st_size if temporary.exists() else 0
                if offset > total:
                    offset = 0
                    temporary.write_bytes(b"")
                remaining = total-offset
                segments = min(4, max(1, remaining//(8*1024*1024)))
                spans = [(offset+remaining*i//segments, offset+remaining*(i+1)//segments)
                         for i in range(segments)] if remaining else []

                def segment(span):
                    start, end = span
                    part = target.with_suffix(f".segment-{start}")
                    request = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end-1}"})
                    with urllib.request.urlopen(request, timeout=90) as response, part.open("wb") as dest:
                        if response.status != 206 or response.headers.get("Content-Range", "").split("/")[0] != f"bytes {start}-{end-1}":
                            raise ValueError("Server did not honor the requested byte range")
                        shutil.copyfileobj(response, dest, 1024*1024)
                    if part.stat().st_size != end-start:
                        raise ValueError("Incomplete byte range")
                    return part

                with ThreadPoolExecutor(max_workers=4) as ranges:
                    parts = list(ranges.map(segment, spans))
                with temporary.open("ab") as dest:
                    for part in parts:
                        with part.open("rb") as src:
                            shutil.copyfileobj(src, dest, 1024*1024)
                for part in parts:
                    part.unlink()
                with temporary.open("rb") as check:
                    actual = hashlib.file_digest(check, "sha256").hexdigest()
                if actual != expected or temporary.stat().st_size != total:
                    temporary.write_bytes(b"")
                    raise ValueError("Published checksum or size mismatch")
                temporary.replace(target)
                return {"file": name, "sha256": expected, "bytes": total}
            except Exception:
                if attempt == 2:
                    raise
                time.sleep(2**attempt)

    results, errors = [], []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(one, x): x["rfilename"] for x in files}
        for future in as_completed(futures):
            try:
                results.append(future.result())
            except Exception as exc:
                errors.append({"file": futures[future], "error": str(exc)})
            if (len(results)+len(errors)) % 10 == 0:
                print(f"{len(results)} verified, {len(errors)} failed of {len(files)}", flush=True)
    manifest = {"repo": REPO, "revision": REV, "dates": dates, "files": sorted(results, key=lambda x: x["file"]),
                "errors": errors, "scope": "BTC top-of-book quote updates; no full depth"}
    (output/"manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    if errors:
        raise RuntimeError(f"{len(errors)} downloads failed; rerun to resume")
    print(f"Verified {len(results)} files across {len(dates)} dates", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--days", type=int, default=30)
    p.add_argument("--workers", type=int, default=6)
    p.add_argument("--output", default="data/research-public/openmarket-quotes-30d")
    a = p.parse_args()
    fetch(a.days, a.workers, a.output)
