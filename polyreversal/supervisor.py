"""Run the local paper collector, bot and dashboard under one process supervisor."""
import argparse
from contextlib import contextmanager
import json
import logging
import os
import sqlite3
import socket
import subprocess
import sys
import time
from pathlib import Path

log = logging.getLogger(__name__)
HEARTBEAT_TIMEOUT = 180
WATCH_INTERVAL = 10
STARTUP_GRACE = 180
SHADOW_TIMEOUT = 240
SHADOW_REPORTS = {"daily_budget_shadow": "daily-budget-shadow.json",
                  "adaptive_hedge_shadow": "adaptive-hedge-shadow.json",
                  "prearmed_hedge_shadow": "prearmed-hedge-shadow.json",
                  "prearmed_budget_shadow": "prearmed-budget-shadow.json",
                  "prearmed_sell_stop_shadow": "prearmed-sell-stop-shadow.json",
                  "strategy_forward": "strategy-forward.json",
                  "feasibility_monitor": "feasibility-status.json",
                  "trade_outcome_audit": "trade-outcome-audit.json"}


def settings(path):
    if not path.exists():
        return {}
    try:
        with sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True) as db:
            return {k: json.loads(v) for k, v in db.execute(
                """SELECT key,value FROM settings WHERE key IN
                ('predictor_status','predictor_heartbeat','bot_status','bot_heartbeat',
                 'stop','predictor_stop')""")}
    except sqlite3.OperationalError:
        return {}


def active(state, now):
    return ((state.get("predictor_status") == "running" and
             now-state.get("predictor_heartbeat", 0) < 120) or
            (state.get("bot_status") == "running" and
             now-state.get("bot_heartbeat", 0) < 120))


def heartbeat_expired(name, state, now):
    """Only inspect owned paper services; stop requests take precedence."""
    if not state or state.get("stop") or state.get("predictor_stop"):
        return False
    prefix = "predictor" if name == "collector" else "bot"
    stamp = state.get(prefix+"_heartbeat")
    return not isinstance(stamp, (int, float)) or now-stamp > HEARTBEAT_TIMEOUT


def shadow_expired(report, now):
    try:
        stamp = json.loads(report.read_text(encoding="utf-8"))["watermark"]
        return not isinstance(stamp, (int, float)) or not 0 <= now-stamp <= SHADOW_TIMEOUT
    except (OSError, ValueError, KeyError, TypeError):
        return True


def commands(db, port, sequence, reference="binance", research_interval=1800):
    db = Path(db)
    common = [sys.executable, "-m", "polyreversal"]
    bot = [sys.executable, "-m", "polyreversal.bot", "--db", str(db),
           "--external-feed", "--resume", "--research-shadows"]
    if sequence:
        bot += ["--sequence", str(sequence)]
    result = {
        "collector": [sys.executable, "-m", "polyreversal.predictor_data", "--db", str(db),
                      "--continuous", "--reference", reference],
        "bot": bot,
        "dashboard": common + ["--db", str(db), "serve", "--port", str(port)],
    }
    if research_interval:
        result["research"] = [sys.executable, "-m", "polyreversal.research_cycle",
                              "--db", str(db), "--interval", str(research_interval)]
        result["ptb_observer"] = [sys.executable, "-m", "polyreversal.ptb_observer",
                                  "--db", str(db), "--observations", str(db.parent/"ptb-observations.sqlite"),
                                  "--interval", "60", "--recent", "0"]
    for module, filename in SHADOW_REPORTS.items():
        if module in ("strategy_forward", "feasibility_monitor", "trade_outcome_audit") and not (
                db.parent/"payoff-policy-v1.json").exists():
            continue
        stem = Path(filename).stem
        result[module] = [sys.executable, "-m", "polyreversal."+module, "--db", str(db),
                          "--state", str(db.parent/(stem+".sqlite")),
                          "--output", str(db.parent.parent/"reports"/filename),
                          "--interval", "60"]
        if module == "strategy_forward":
            result[module] += ["--artifact", str(db.parent/"payoff-policy-v1.json")]
        if module == "feasibility_monitor":
            result[module] = [sys.executable, "-m", "polyreversal.feasibility_monitor", "--db", str(db),
                "--journal", str(db.parent/"strategy-forward.sqlite"),
                "--state", str(db.parent/"signal-feasibility-v6.sqlite"),
                "--artifact", str(db.parent/"payoff-policy-v1.json"),
                "--output", str(db.parent.parent/"reports"/filename), "--interval", "60"]
        if module == "trade_outcome_audit":
            result[module] = [sys.executable, "-m", "polyreversal.trade_outcome_audit", "--db", str(db),
                "--journal", str(db.parent/"strategy-forward.sqlite"),
                "--diagnostic", str(db.parent/"signal-feasibility-v6.sqlite"),
                "--artifact", str(db.parent/"payoff-policy-v1.json"),
                "--output", str(db.parent.parent/"reports"/filename), "--interval", "60"]
    return result


def stop_command(name, db):
    module = "polyreversal.predictor_data" if name == "collector" else "polyreversal.bot"
    return [sys.executable, "-m", module, "--db", str(db), "--stop"]


def check_dashboard_port(port):
    if not 1 <= port <= 65535:
        raise ValueError("Dashboard port must be between 1 and 65535")
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", port))
    except OSError as exc:
        raise RuntimeError(f"Dashboard port {port} is unavailable") from exc


def check_shadow_locks(db):
    """Detect standalone workers before launching a competing supervisor."""
    for name, filename in SHADOW_REPORTS.items():
        stem = "signal-feasibility-v6" if name == "feasibility_monitor" else Path(filename).stem
        lock = Path(db).parent / (stem+".lock")
        if name == "trade_outcome_audit":
            lock = Path(db).parent.parent / "reports" / (stem+".lock")
        if lock.exists():
            try:
                with exclusive(lock):
                    pass
            except RuntimeError as exc:
                raise RuntimeError(f"Paper shadow already running: {lock}") from exc


@contextmanager
def exclusive(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            try:
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise RuntimeError(f"Another process holds the lock: {path}") from exc
        else:
            import fcntl
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise RuntimeError(f"Another process holds the lock: {path}") from exc
        yield


def supervise(db, port, sequence=None, log_dir=Path("reports/supervisor"), reference="binance",
              duration=None, research_interval=1800):
    if duration is not None and duration <= 0:
        raise ValueError("Duration must be positive")
    if research_interval is not None and research_interval <= 0:
        raise ValueError("Research interval must be positive")
    check_dashboard_port(port)
    check_shadow_locks(db)
    db, log_dir = Path(db), Path(log_dir)
    if research_interval:
        lock = db.parent/"ptb-observations.sqlite.lock"
        if lock.exists():
            with exclusive(lock):
                pass
    with exclusive(db.with_suffix(db.suffix+".supervisor.lock")):
        _supervise(db, port, sequence, log_dir, reference, duration, research_interval)


def _supervise(db, port, sequence, log_dir, reference, duration, research_interval):
    from .predictor_data import validate_reference
    validate_reference(reference)
    if active(settings(db), time.time()):
        raise RuntimeError("A collector or paper bot is already active for this database")
    log_dir.mkdir(parents=True, exist_ok=True)
    specs = commands(db, port, sequence, reference, research_interval)
    if "research" in specs:
        specs["research"] += ["--output", str(log_dir/"research-cycle.json")]
    children, handles = {}, {}
    failures = dict.fromkeys(specs, 0)
    retry = dict.fromkeys(specs, 0.0)
    started = {}
    misses = dict.fromkeys(specs, 0)
    next_watch = 0
    deadline = time.monotonic()+duration if duration is not None else float("inf")
    try:
        for name in specs:
            handles[name] = (log_dir / (name+".log")).open("ab", buffering=0)
        while True:
            now = time.monotonic()
            if now >= deadline:
                return
            watching = now >= next_watch
            state = settings(db) if watching else {}
            if watching:
                next_watch = now + WATCH_INTERVAL
            for name, cmd in specs.items():
                child = children.get(name)
                if child is not None:
                    code = child.poll()
                    if code is None:
                        if (watching and name in ("collector", "bot", *SHADOW_REPORTS)
                                and now-started[name] >= STARTUP_GRACE):
                            expired = (shadow_expired(db.parent.parent/"reports"/SHADOW_REPORTS[name], time.time())
                                       if name in SHADOW_REPORTS else heartbeat_expired(name, state, time.time()))
                            misses[name] = misses[name]+1 if expired else 0
                            if misses[name] >= 2:
                                log.warning("%s heartbeat expired twice; restarting owned child", name)
                                child.terminate()
                                try:
                                    child.wait(timeout=15)
                                except subprocess.TimeoutExpired:
                                    child.kill()
                                    child.wait()
                                del children[name]
                                misses[name] = 0
                                failures[name] += 1
                                retry[name] = now + min(60, 2**min(failures[name], 6))
                                continue
                        if now-started[name] > 300:
                            failures[name] = 0
                        continue
                    del children[name]
                    if code == 0:
                        log.info("%s stopped normally", name)
                        return
                    failures[name] += 1
                    retry[name] = now + min(60, 2**min(failures[name], 6))
                    log.warning("%s exited with %s; retrying", name, code)
                if now >= retry[name]:
                    if name == "bot":
                        from .recovery_guard import check
                        errors = check(db)
                        if errors:
                            raise RuntimeError("Paper recovery guard rejected startup: " + "; ".join(errors))
                    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                    children[name] = subprocess.Popen(cmd, stdout=handles[name],
                        stderr=subprocess.STDOUT, creationflags=flags)
                    started[name] = now
                    misses[name] = 0
            time.sleep(2)
    except KeyboardInterrupt:
        log.info("Stopping owned paper services")
    finally:
        # Stop research workers together before waiting for paper services.
        for name, child in children.items():
            if (name in ("dashboard", "research", "ptb_observer") or name in SHADOW_REPORTS) and child.poll() is None:
                child.terminate()
        for name in ("bot", "collector"):
            child = children.get(name)
            if child is not None and child.poll() is None:
                try:
                    subprocess.run(stop_command(name, db), check=False, timeout=30,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except subprocess.TimeoutExpired:
                    log.warning("Stop request timed out for %s", name)
        for name, child in children.items():
            try:
                child.wait(timeout=120)
            except subprocess.TimeoutExpired:
                log.warning("%s did not stop within 120 seconds", name)
                child.terminate()
                child.wait()
        for handle in handles.values():
            handle.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--db", default="data/predictor-live.sqlite")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--sequence", help="Optional frozen research-shadow artifact")
    p.add_argument("--reference", choices=("binance", "chainlink", "both", "none"), default="binance")
    p.add_argument("--logs", default="reports/supervisor")
    p.add_argument("--duration", type=float, help="Optional run duration in seconds")
    p.add_argument("--research-interval", type=float, default=1800,
                   help="Seconds between read-only research cycles")
    p.add_argument("--no-auxiliary-research", action="store_true",
                   help="Skip the periodic research cycle and price-to-beat observer")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO)
    supervise(a.db, a.port, a.sequence, a.logs, a.reference, a.duration,
              None if a.no_auxiliary_research else a.research_interval)


if __name__ == "__main__":
    main()
