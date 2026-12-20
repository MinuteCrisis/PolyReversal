"""Exercise the real paper supervisor twice using an isolated temporary database."""
import json
from contextlib import closing
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request


def run():
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="polyreversal-lifecycle-") as tmp:
        folder = Path(tmp)
        db = folder / "data" / "paper.sqlite"
        db.parent.mkdir()
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        results = []
        for cycle in range(2):
            logs = folder / ("logs-" + str(cycle))
            cmd = [sys.executable, "-B", "-m", "polyreversal.supervisor", "--db", str(db),
                   "--port", str(port), "--reference", "none", "--logs", str(logs),
                   "--duration", "25", "--research-interval", "1800"]
            if cycle == 0 and os.name == "nt" and shutil.which("pwsh"):
                cmd = ["pwsh", "-NoProfile", "-File", str(root/"scripts"/"start-paper.ps1"),
                       "-Database", str(db), "-Port", str(port), "-Reference", "none",
                       "-Logs", str(logs), "-Duration", "25"]
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            with (folder / ("supervisor-" + str(cycle) + ".log")).open("wb") as log:
                child = subprocess.Popen(cmd, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
                http_ok = False
                deadline = time.monotonic() + 22
                while child.poll() is None and time.monotonic() < deadline:
                    try:
                        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2) as response:
                            http_ok = response.status == 200
                    except OSError:
                        pass
                    time.sleep(1)
                code = child.wait(timeout=160)
            state, tables = {}, {}
            if db.exists():
                with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro", uri=True)) as conn:
                    tables = {name: conn.execute('SELECT COUNT(*) FROM "'+name+'"').fetchone()[0]
                              for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
                              if name.replace('_', '').isalnum()}
                    if "settings" in tables:
                        state = {k: json.loads(v) for k,v in conn.execute(
                            "SELECT key,value FROM settings WHERE key IN ('predictor_status','bot_status')")}
            errors = (folder / ("supervisor-" + str(cycle) + ".log")).read_text(errors="replace")[-2000:]
            results.append({"cycle":cycle+1,"startup":"wrapper" if "-File" in cmd else "supervisor",
                            "exit":code,"dashboard_http_200":http_ok,
                            "state_after_stop":state,"table_counts":tables,"supervisor_log_tail":errors})
            if code or not http_ok:
                break
        return results


if __name__ == "__main__":
    result = run()
    Path("reports").mkdir(exist_ok=True)
    Path("reports/isolated-lifecycle.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
