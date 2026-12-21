"""Index existing research notes and implementation entry points."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT/"docs"
SKIP = {"phase2-research-inventory.md", "strategy-discovery-report.md",
        "historical-data-quality-report.md", "forward-evaluation-guide.md"}


def build():
    lines = ["# Research and implementation inventory", "",
        "Each linked note retains its original assumptions, results and reproduction commands. "
        "The phase-two comparison maps the evaluated strategy families to these notes.", "",
        "## Existing notes", ""]
    for p in sorted(DOCS.glob("*.md")):
        if p.name in SKIP:
            continue
        text = p.read_text(encoding="utf-8-sig")
        title = next((s.strip("# ") for s in text.splitlines() if s.startswith("# ")), p.stem)
        lines.append(f"- [{title}]({p.name})")
    lines += ["", "## Implemented research modules", "",
        "The modules below contain the existing replay, scoring and research implementations. "
        "The paper application owns execution and risk accounting.", ""]
    modules = sorted((ROOT/"polyreversal").glob("*.py"))
    for p in modules:
        text = p.read_text(encoding="utf-8-sig")
        desc = text.split('"""', 2)[1].splitlines()[0] if text.count('"""') >= 2 else ""
        if desc and any(w in p.stem for w in ("study", "research", "gate", "predict", "shadow",
                "simulator", "audit", "forecast", "replay", "stopping", "walk", "calibration")):
            lines.append(f"- [{p.stem}](../polyreversal/{p.name}) — {desc}")
    return "\n".join(lines)+"\n"


if __name__ == "__main__":
    (DOCS/"phase2-research-inventory.md").write_text(build(), encoding="utf-8")
