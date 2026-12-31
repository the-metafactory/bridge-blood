"""Explainable recommendations. No worker actions or external model calls."""
from collections import Counter

import policy
import timeline

ORDER = {"question": 0, "decision": 1, "failure": 2, "uncertain": 3, "ready": 4,
         "overdue": 5, "disconnected": 6, "silent": 7, "interrupted": 8}
ACTIONS = {"question": "Open i → Enter, verify the current turn, then a to answer",
           "decision": "Open i → Enter and inspect the decision evidence",
           "failure": "Open i → Enter and inspect the failed attempt before retrying",
           "ready": "Open i → Enter to read the review and verify its commit",
           "gap": "Open H and restore coverage before relying on these results"}


def recommend(state, data, edges, project, now):
    snapshot = policy.view(state, now)
    if not snapshot["fresh"]:
        return ["Monitor stale or paused · open H and restore fresh coverage before prioritizing"]
    required = {name: timeline.prerequisites(edges, name) for name, _ in edges}
    scope = required.get(project, set()) | {project}
    history = Counter((name, kind) for at, name, _, kind, _ in data.get("events", [])
                      if 0 <= now-at <= 7*86400)
    ranked = []
    for row in snapshot["rows"]:
        if row["lane"] in ("History", "Info", "Coverage"):
            continue
        name = row["link"].get("project") or "Unassigned"
        if project and name not in scope:
            continue
        kind = row["kind"]
        downstream = sorted(p for p, deps in required.items() if name in deps)
        count = history[name, kind]
        reasons = [policy.LABEL[kind], "#" + row["ref"][:8]]
        if downstream:
            reasons.append("required by " + ", ".join(downstream))
        if count > 1:
            reasons.append(f"{count} {kind} observations in 7 days")
        step = ACTIONS.get(kind, row["next"])
        if kind == "failure" and count > 1:
            step = "Compare failures in T, then inspect evidence in i before retrying"
        rank = (kind not in policy.URGENT, -len(downstream), ORDER.get(kind, 9), -count, row["at"])
        ranked.append((rank, " · ".join([policy.clean(name, 512), *reasons, step])))
    lines = [line for _, line in sorted(ranked)]
    if not lines:
        lines.append("No current unmuted blockers or checks in scope · P to inspect projects")
    if project and required.get(project):
        lines.append("Prerequisites for " + project + " · " + ", ".join(sorted(required[project])))
    if any(s["coverage"] != "ready" for s in state.get("coverage", [])):
        lines.append("Incomplete source coverage · H for gaps")
    return lines
