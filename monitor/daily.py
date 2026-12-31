"""A bounded, point-in-time briefing for each scheduled digest."""
from collections import Counter, defaultdict
from typing import NamedTuple


PRIORITY = ("question", "decision", "failure", "uncertain", "ready", "overdue",
            "interrupted", "disconnected", "silent", "notice")


class Briefing(NamedTuple):
    header: list
    names: list
    groups: dict
    priorities: list
    start: str


def project(row):
    name = row.get("project")
    return name if name and name != "Unlinked" else "Unassigned"


def activity(sample, incidents, start, now):
    groups = defaultdict(Counter)
    for source in sample["sources"]:
        if source["source"] == "soma" or source["coverage"] == "unavailable":
            continue
        for row in source["rows"]:
            if row["state"] in ("working", "waiting") and row["at"] <= now * 1000:
                groups[project(row)][row["state"]] += 1
    for item in incidents:
        if item["kind"] == "finished" and start <= item["opened"] <= now:
            groups[project(item.get("link", {}))]["completion notices"] += 1
    return groups


def build(state, sample, here, window, *, clean, unmuted, guidance):
    slot, start, expiry = window
    now = int(here.timestamp())
    incidents = state["incidents"].values()
    groups = activity(sample, incidents, start.timestamp(), now)
    priorities = []
    gaps = unknown = muted = 0
    for item in incidents:
        if not item["open"]:
            continue
        if not item["known"]:
            unknown += 1
        elif item["kind"] == "gap":
            gaps += 1
        elif item["kind"] != "finished":
            if not unmuted(item, now):
                muted += 1
                continue
            priorities.append(item)
            stat = "pending decisions" if item["kind"] in ("question", "decision") else "checks"
            groups[project(item.get("link", {}))][stat] += 1
    order = {kind: index for index, kind in enumerate(PRIORITY)}
    priorities.sort(key=lambda i: (order.get(i["kind"],len(order)), i["opened"], i["id"]))
    names = list(dict.fromkeys([project(i.get("link", {})) for i in priorities] + sorted(groups)))
    heading = "Evening summary" if slot == "evening" else "Morning plan"
    decisions = sum(group["pending decisions"] for group in groups.values())
    header = [f"{heading} · {here:%Y-%m-%d %H:%M} Zurich",
              "Snapshot · recheck the inbox before acting",
              f"Pending decisions · {decisions} / Acknowledged or snoozed · {muted}",
              f"Coverage gaps · {gaps} / Unknown · {unknown}"]
    brief = Briefing(header, names, groups, priorities, start.strftime("%d %b %H:%M"))
    return dict(until=int(expiry.timestamp()), local=render(brief,guidance,clean,remote=False),
                receiver=render(brief,guidance,clean,remote=True))


def render(brief, guidance, clean, *, remote):
    header, names, groups, priorities, start = brief
    labels = {name: f"Project {i}" if remote else clean(name, 90)
              for i, name in enumerate(names, 1)}
    lines = header + [f"Priorities · {len(priorities)}"]
    for item in priorities[:8]:
        label = labels[project(item.get("link", {}))]
        title = "" if remote else " · " + clean(item["title"], 100)
        action = guidance(item["kind"])
        lines.append(f'{action} · #{item["id"][:8]} · {label}{title}')
    if len(priorities) > 8:
        lines.append(f"{len(priorities)-8} more · see inbox")
    lines.append(f"Activity by group · completion notices since {start}")
    for name in names[:32]:
        counts = " · ".join(f"{kind} {n}" for kind, n in groups[name].items())
        lines.append(f"{labels[name]} · {counts}")
    if len(names) > 32:
        lines.append(f"{len(names)-32} more groups · see projects")
    return lines
