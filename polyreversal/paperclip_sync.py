"""Prepare or publish reviewed PolyReversal tasks to a local Paperclip instance."""
import argparse
import hashlib
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .coordination_packet import packet


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Paperclip redirects are disabled")


def endpoint(base, company):
    url = urllib.parse.urlsplit(base)
    port = url.port  # Reject malformed and out-of-range ports.
    if (url.scheme != "http" or url.hostname not in ("127.0.0.1", "::1", "localhost")
            or url.username or url.password or url.query or url.fragment or url.path not in ("", "/")):
        raise ValueError("Use a loopback HTTP Paperclip base URL")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", company):
        raise ValueError("Invalid company ID")
    # Pin localhost to a numeric loopback address to avoid DNS resolution.
    host = "[::1]" if url.hostname == "::1" else "127.0.0.1"
    authority = host + (":"+str(port) if port is not None else "")
    return "http://"+authority+"/api/companies/"+company+"/issues"


def proposals(review, coordinator=None):
    if review.get("format") != "polyreversal-local-review-v1":
        raise ValueError("Unsupported review packet")
    # Use locally defined task text. Packets can supply aggregate numbers only.
    template = packet()
    evidence = {}
    for group, fields in {
        "calibration": ("markets", "market_weighted_brier", "market_weighted_ece"),
        "fixed_cross": ("brier", "net_per_eligible_at_half"),
        "lead_lag": ("brier", "net_per_eligible_at_half")}.items():
        source = (review.get("evidence", {}).get("calibration", {}) if group == "calibration"
                  else review.get("evidence", {}).get("lead_lag", {}).get(group, {}))
        import math
        clean = {k: source[k] for k in fields
                 if type(source.get(k)) in (int, float) and math.isfinite(source[k])}
        if clean:
            evidence[group] = clean
    result = []
    for task in template["tasks"]:
        marker = "polyreversal-task-"+hashlib.sha256(
            (task["role"]+":"+task["title"]).encode()).hexdigest()[:20]
        body = "\n".join(["<!-- "+marker+" -->", "Role: "+task["role"],
            "Acceptance criteria", *["- "+x for x in task["acceptance"]],
            "Aggregate research evidence", "```json", json.dumps(evidence, indent=2), "```"])
        result.append({"title": task["title"], "description": body,
                       "status": "backlog", "priority": "medium", "marker": marker})
    if coordinator:
        if not re.fullmatch(r"[A-Za-z0-9_-]+", coordinator):
            raise ValueError("Invalid coordinator agent ID")
        marker = "polyreversal-coordinator-v1"
        description = "\n".join(["<!-- "+marker+" -->",
            "Coordinate PolyReversal research. Review existing issues before delegating.",
            "Assign independent research and review tasks. Track results and avoid duplicate work.",
            "Keep paper policies and credentials protected. Report evidence and limitations.",
            "Suggested tasks", *["- "+t["title"] for t in result]])
        result.append({"title": "Coordinate PolyReversal research", "description": description,
                       "status": "todo", "priority": "medium", "marker": marker,
                       "assigneeAgentId": coordinator})
    return result


def sync(base, company, tasks, publish=False, token=None):
    url = endpoint(base, company)
    if not publish:
        return {"mode": "dry_run", "tasks": tasks}
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    def call(method, payload=None):
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = "Bearer "+token
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode()
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with opener.open(req, timeout=15) as response:
            return json.load(response)
    existing = call("GET")
    if isinstance(existing, dict):
        existing = existing.get("issues")
    if not isinstance(existing, list):
        raise ValueError("Unexpected Paperclip issue-list response")
    descriptions = [str(i.get("description", "")) for i in existing if isinstance(i, dict)]
    results = []
    for task in tasks:
        if any(task["marker"] in d for d in descriptions):
            results.append({"title": task["title"], "status": "already_exists"})
            continue
        payload = {k:v for k,v in task.items() if k != "marker"}
        # A failed POST can still have committed. Never retry it automatically.
        created = call("POST", payload)
        descriptions.append(task["description"])
        results.append({"title": task["title"], "status": "created",
                        "id": created.get("id") if isinstance(created, dict) else None})
    return {"mode": "published", "results": results}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--packet", required=True)
    p.add_argument("--base", default="http://127.0.0.1:3100")
    p.add_argument("--company", required=True)
    p.add_argument("--publish", action="store_true", help="Create backlog issues on the local instance")
    p.add_argument("--coordinator-agent", help="Assign a coordination issue to this local Paperclip agent")
    a = p.parse_args()
    review = json.loads(Path(a.packet).read_text(encoding="utf-8"))
    try:
        result = sync(a.base, a.company, proposals(review, a.coordinator_agent), a.publish,
                      os.environ.get("PAPERCLIP_API_KEY"))
    except (OSError, ValueError, urllib.error.URLError) as exc:
        p.exit(1, "Paperclip sync failed. Check existing issues before retrying. "+str(exc)+"\n")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
