"""Download the Kresmion 15-minute public research dataset in ranges."""
import argparse
import concurrent.futures
import json
import time
import urllib.request
from pathlib import Path

REVISION = "c17800caa413042941bbd8a9f266b23b6f5f8ed4"
BASE = ("https://huggingface.co/datasets/Solal9/polymarket-crypto-updown-binary/resolve/"
        + REVISION + "/")
CHUNK = 8*1024*1024


def request_range(name, first, last):
    for attempt in range(5):
        try:
            req = urllib.request.Request(BASE+name, headers={"Range": f"bytes={first}-{last}"})
            with urllib.request.urlopen(req, timeout=90) as response:
                if response.status != 206:
                    raise OSError("Server did not honor byte range")
                content_range = response.headers["Content-Range"]
                data = response.read()
                if len(data) != last-first+1:
                    raise OSError("Incomplete range")
                return data, int(content_range.split("/")[-1])
        except (OSError, ValueError):
            if attempt == 4:
                raise
            time.sleep(2**attempt)


def download(directory, coins):
    directory.mkdir(parents=True, exist_ok=True)
    names = [f"polymarket_{coin}_15m_{kind}.csv" for coin in coins for kind in ("snapshots", "orderbook")]
    sizes = {}
    for name in names:
        _, sizes[name] = request_range(name, 0, 0)
    jobs = []
    for name, size in sizes.items():
        if (directory/name).exists() and (directory/name).stat().st_size == size:
            continue
        chunks = directory/(name+".chunks")
        chunks.mkdir(exist_ok=True)
        for start in range(0, size, CHUNK):
            end = min(size-1, start+CHUNK-1)
            path = chunks/str(start)
            if not path.exists() or path.stat().st_size != end-start+1:
                jobs.append((name, start, end, path))
    def fetch(job):
        name, start, end, path = job
        data, _ = request_range(name, start, end)
        path.write_bytes(data)
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        for i, _ in enumerate(pool.map(fetch, jobs), 1):
            if i % 20 == 0:
                print(f"Downloaded {i}/{len(jobs)} ranges", flush=True)
    for name, size in sizes.items():
        target = directory/name
        if target.exists() and target.stat().st_size == size:
            continue
        with target.open("wb") as f:
            for start in range(0, size, CHUNK):
                f.write((directory/(name+".chunks")/str(start)).read_bytes())
    (directory/"source.json").write_text(json.dumps({"revision": REVISION,
        "source": "https://huggingface.co/datasets/Solal9/polymarket-crypto-updown-binary",
        "attribution": "Kresmion.com / Solal9, CC BY 4.0", "sizes": sizes}, indent=2), encoding="utf-8")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--directory", type=Path, default=Path("data/kresmion-15m"))
    p.add_argument("--coins", default="btc,eth,sol,xrp")
    args = p.parse_args()
    coins = args.coins.split(",")
    if not coins or any(c not in ("btc", "eth", "sol", "xrp") for c in coins):
        p.error("Coins must be btc,eth,sol,xrp")
    download(args.directory, coins)


if __name__ == "__main__":
    main()
