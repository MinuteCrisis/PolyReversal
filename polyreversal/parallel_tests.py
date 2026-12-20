"""Run independent unittest modules in bounded parallel subprocesses."""
import argparse
import os
import subprocess
import sys
import time
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def modules(suite):
    counts = Counter()
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            counts.update(modules(item))
        else:
            counts[type(item).__module__] += 1
    return counts


def partition(counts, workers):
    groups = [[] for _ in range(workers)]
    loads = [0]*workers
    for name, count in sorted(counts.items(), key=lambda x: (-x[1], x[0])):
        index = min(range(workers), key=lambda i: loads[i])
        groups[index].append(name)
        loads[index] += count
    return [group for group in groups if group]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    p.add_argument("--tests", default="tests")
    p.add_argument("--modules", nargs="+", help=argparse.SUPPRESS)
    a = p.parse_args()
    if a.workers < 1:
        p.error("Workers must be positive")
    if a.modules:
        sys.path.insert(0, str(Path(a.tests).resolve()))
        suite = unittest.defaultTestLoader.loadTestsFromNames(a.modules)
        raise SystemExit(not unittest.TextTestRunner(verbosity=0).run(suite).wasSuccessful())
    loader = unittest.TestLoader()
    suite = loader.discover(a.tests)
    if loader.errors:
        print("\n".join(loader.errors), file=sys.stderr)
        raise SystemExit(1)
    counts = modules(suite)
    groups = partition(counts, min(a.workers, max(1, len(counts))))
    if not groups:
        print("No tests discovered", file=sys.stderr)
        raise SystemExit(1)
    started = time.monotonic()
    def run(group):
        return subprocess.run([sys.executable, "-m", "polyreversal.parallel_tests", "--tests",
                               a.tests, "--modules", *group], capture_output=True, text=True)
    with ThreadPoolExecutor(max_workers=len(groups)) as pool:
        results = list(pool.map(run, groups))
    for result in results:
        if result.returncode:
            print(result.stdout, result.stderr, file=sys.stderr)
    failed = sum(r.returncode != 0 for r in results)
    print(f"{sum(counts.values())} tests, {len(groups)} workers, "
          f"{time.monotonic()-started:.2f}s, {failed} failed worker(s)")
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
