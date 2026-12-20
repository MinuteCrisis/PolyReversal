"""Run independent historical entry-price studies with bounded parallelism."""
import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

from .entry_price_study import run


def study(job):
    source, output, fees, indexed = job
    result = run(source, fees, indexed)
    path = Path(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix+".tmp")
    temporary.write_text(json.dumps(result, indent=2, allow_nan=False), encoding="utf-8")
    temporary.replace(path)
    return str(path)


def jobs(sources, directory, fees="recorded", indexed=True):
    paths = [Path(p).resolve() for p in sources]
    if not paths or len(set(paths)) != len(paths):
        raise ValueError("Provide distinct source databases")
    outputs = [Path(directory)/(p.stem+"-entry-price.json") for p in paths]
    if len(set(outputs)) != len(outputs):
        raise ValueError("Source filenames must be distinct")
    return [(str(p), str(out), fees, indexed) for p,out in zip(paths, outputs)]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("databases", nargs="+")
    p.add_argument("--output-dir", default="reports/batch")
    p.add_argument("--workers", type=int, default=min(2, os.cpu_count() or 1))
    p.add_argument("--fee-scenario", choices=("recorded", "current_category", "zero"), default="recorded")
    p.add_argument("--no-index", action="store_true", help="Avoid temporary database copies")
    a = p.parse_args()
    if a.workers < 1:
        p.error("Workers must be positive")
    try:
        tasks = jobs(a.databases, a.output_dir, a.fee_scenario, not a.no_index)
    except ValueError as exc:
        p.error(str(exc))
    with ProcessPoolExecutor(max_workers=min(a.workers, len(tasks))) as pool:
        futures = [pool.submit(study, task) for task in tasks]
        for future in as_completed(futures):
            print(f"Completed {future.result()}", flush=True)


if __name__ == "__main__":
    main()
