"""Read compact paper-shadow reports for the local dashboard."""
import json
from pathlib import Path

REPORTS = ("daily-budget-shadow.json", "adaptive-hedge-shadow.json", "prearmed-hedge-shadow.json",
           "prearmed-budget-shadow.json", "prearmed-sell-stop-shadow.json", "strategy-forward.json")


def read(directory, now, max_age=180):
    result = {}
    for filename in REPORTS:
        path = Path(directory)/filename
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            age = now-float(data["watermark"])
            result[filename.removesuffix(".json")] = {
                "start": data["start"], "watermark": data["watermark"],
                "age_seconds": round(age, 1), "stale": age < 0 or age > max_age,
                "models": data["models"]}
        except (OSError, ValueError, KeyError, TypeError):
            result[filename.removesuffix(".json")] = {"status": "unavailable"}
    return result
