"""Measure bounded, read-only local diagnostic commands."""
import argparse
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TASKS = {
    "readiness": ["polyreversal.readiness"],
    "fill_audit": ["polyreversal.shadow_fill_audit"],
    "forward_status": ["polyreversal.prearmed_budget_forward", "evaluate",
                       "--manifest", "data/forward-prearmed-budget-v1.json"],
    "pnl": ["polyreversal.pnl_report"],
    "opportunity_audit": ["polyreversal.opportunity_audit"],
    "research_cycle": ["polyreversal.research_cycle"],
}
DEFAULT_TASKS = ("pnl", "readiness", "fill_audit", "forward_status")


def measure(name, timeout=30):
    if name not in TASKS or not 0 < timeout <= 120:
        raise ValueError("Unknown task or invalid timeout")
    start = time.perf_counter()
    with tempfile.TemporaryDirectory() as directory:
        cmd = [sys.executable, "-m", *TASKS[name]]
        if name in ("pnl", "opportunity_audit", "research_cycle"):
            cmd += ["--output", str(Path(directory)/"report.json")]
        try:
            result = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                    text=True, timeout=timeout, check=False)
            status = "ok" if result.returncode == 0 else "failed"
            code = result.returncode
        except subprocess.TimeoutExpired:
            status, code = "timed_out", None
    return {"task": name, "status": status, "exit_code": code,
            "wall_seconds": round(time.perf_counter()-start, 3), "timeout_seconds": timeout}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--tasks", nargs="+", choices=list(TASKS), default=list(DEFAULT_TASKS))
    p.add_argument("--timeout", type=float, default=30)
    a = p.parse_args()
    print(json.dumps([measure(name, a.timeout) for name in a.tasks], indent=2))


if __name__ == "__main__":
    main()
