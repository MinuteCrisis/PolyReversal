"""Preserve a pre-release diagnostic journal when upgrading its reporting code."""
import argparse
import json
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from .feasibility_monitor import diagnostic_signature


def migrate(source, destination, artifact):
    source, destination = Path(source), Path(destination)
    if source.resolve() == destination.resolve():
        raise ValueError("Use a new destination")
    policy = json.loads(Path(artifact).read_text(encoding="utf-8"))
    with closing(sqlite3.connect(source.resolve().as_uri()+"?mode=ro", uri=True)) as src:
        row = src.execute("SELECT signature FROM meta WHERE id=1").fetchone()
        if not row:
            raise ValueError("Source has no diagnostic identity")
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb"):
            pass
        with closing(sqlite3.connect(destination)) as dst:
            src.backup(dst)
            dst.execute("CREATE TABLE IF NOT EXISTS migrations (ts REAL, old_signature TEXT, new_signature TEXT, source TEXT)")
            signature = diagnostic_signature(policy)
            dst.execute("INSERT INTO migrations VALUES (?,?,?,?)", (time.time(), row[0], signature, str(source)))
            dst.execute("UPDATE meta SET signature=? WHERE id=1", (signature,))
            dst.commit()
            if dst.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise RuntimeError("Destination integrity check failed")
    return str(destination)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source")
    p.add_argument("destination")
    p.add_argument("--artifact", default="data/payoff-policy-v1.json")
    a = p.parse_args()
    print(migrate(a.source, a.destination, a.artifact))
