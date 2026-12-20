"""Export the text project and research context for external review."""
import argparse
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTENSIONS = {".py", ".md", ".ps1", ".html", ".json", ".toml", ".yml", ".yaml"}
SECRET = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----.*?-----END (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
                    r"|\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|sk-[A-Za-z0-9_-]{30,})"
                    r"|(?<![A-Za-z0-9])0x[a-fA-F0-9]{64}(?![A-Za-z0-9])", re.S)
LOCAL_PATH = re.compile(r"[A-Za-z]:[\\/]Users[\\/][^\\/\s\"']+(?:[\\/][^\s\"'`<>]*)?", re.I)


def clean(text):
    return LOCAL_PATH.sub("[local path]", SECRET.sub("[redacted]", text))


def files():
    selected = [ROOT/name for name in ("README.md", "pyproject.toml", "config.example.json", ".gitignore")]
    for folder in ("polyreversal", "tests", "docs", "scripts", ".github"):
        selected.extend(p for p in (ROOT/folder).rglob("*") if p.is_file() and not p.is_symlink()
                        and p.suffix.lower() in EXTENSIONS and "__pycache__" not in p.parts)
    return sorted({p for p in selected if p.is_file()}, key=lambda p: p.relative_to(ROOT).as_posix())


def snapshot():
    result = {}
    for stem in ("prearmed-hedge-shadow", "prearmed-budget-shadow", "prearmed-sell-stop-shadow",
                 "daily-budget-shadow", "adaptive-hedge-shadow"):
        path = ROOT/"data"/(stem+".sqlite")
        if not path.exists():
            continue
        try:
            with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True, timeout=2)) as db:
                row = db.execute("SELECT payload FROM shadow WHERE id=1").fetchone()
                if not row:
                    continue
                data = json.loads(row[0])
                result[stem] = {"start": data.get("start"), "watermark": data.get("watermark"),
                                "models": {name: {k: model.get(k) for k in
                                    ("starting", "ending", "net_profit", "trades", "open_positions", "max_drawdown_settled")}
                                    for name, model in data["models"].items()}}
        except (sqlite3.Error, ValueError, KeyError):
            result[stem] = {"status": "unavailable"}
    return result


def export(output, plan=None):
    sections = ["POLYREVERSAL PROJECT REVIEW\nUTF-8 text export\n",
        "Review request for DeepSeek DeepThink\n"
        "Please review the complete project and suggest concrete ways to improve reversal prediction "
        "and net P&L. Identify leakage, execution assumptions, failure modes and high-impact changes. "
        "Prioritize experiments with chronological holdouts and fee-aware $25 portfolio simulations. "
        "The research target is $2/day, with no guaranteed return. Do not assume every reversal is predictable. "
        "Explain what evidence would support or reject each recommendation.\n",
        "Current paper snapshot (UTC export time "+datetime.now(timezone.utc).isoformat()+")\n"
        +json.dumps(snapshot(), indent=2, allow_nan=False)+"\n",
        "Export scope\nAll project Python, tests, documentation, scripts, configuration examples and CI text. "
        "Raw market databases, reports, runtime binaries, credentials and Git internals are omitted. "
        "Paper P&L is simulated. Forward validation and live execution remain unverified.\n"]
    if plan:
        sections.append("===== ORIGINAL DEVELOPMENT PLAN =====\n"+clean(Path(plan).read_text(encoding="utf-8-sig")))
    selected = files()
    sections.append("===== FILE INDEX =====\n"+"\n".join(p.relative_to(ROOT).as_posix() for p in selected))
    for path in selected:
        sections.append("===== FILE "+path.relative_to(ROOT).as_posix()+" =====\n"
                        +clean(path.read_text(encoding="utf-8-sig", errors="replace")))
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n\n".join(sections)+"\n", encoding="utf-8")
    return len(selected), output.stat().st_size


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=str(ROOT/"reports"/"PolyReversal-DeepSeek.txt"))
    parser.add_argument("--plan", help="Original development plan text file")
    args = parser.parse_args()
    count, size = export(args.output, args.plan)
    print(f"Exported {count} files, {size:,} bytes")
