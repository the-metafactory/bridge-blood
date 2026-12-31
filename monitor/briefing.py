"""Local briefing built from existing evidence. The reading cursor is independent of alert state."""
import argparse
import json
import time

import policy
import argparse
import json
import timeline
from insights import clean
from storage import lock, read, save, transaction


def when(stamp):
    return policy.local(stamp).strftime("%d %b %H:%M")


def recovery(kind, fallback):
    return {
        "interrupted": "Interrupted · u check follow-ups and current owner before resuming in Rex",
        "disconnected": "Disconnected · H check coverage, then check the original pane before restarting",
        "uncertain": "Delivery uncertain · u reconcile the receipt in Rex before retrying",
        "silent": "Quiet · inspect the last turn in Rex before acting",
        "gap": "H check coverage before relying on this interval",
    }.get(kind, fallback)


def coverage_lines(view, state, data):
    lines = []
    if not view["fresh"] or not data.get("sampled") or data["sampled"] < state["sampled"]:
        lines.append("Monitoring gap · evidence missing or stale · H check health")
    for src in state.get("coverage",[]):
        if src.get("coverage")!="ready":
            lines.append("Partial coverage · "+clean(src["host"])+" / "+clean(src["source"])+" · H")
    for repo in data.get("missing",[]):
        lines.append("Git history unavailable · "+clean(repo)+" · T")
    return lines


def inbox_lines(view):
    lines, links = [], []
    rows = [r for r in view["rows"] if r["lane"] not in ("History","Info")]
    if rows:
        lines.append("Decisions and recovery · number selects the inbox item")
    for row in rows[:20]:
        prefix = "i "
        if len(links)<9:
            links.append(row["ref"])
            prefix = "["+str(len(links))+"] "
        lines.append(prefix+clean(row["label"],240)+" · "+clean(recovery(row["kind"],row["next"]),180))
    if len(rows)>20:
        lines.append("i · "+str(len(rows)-20)+" more inbox items")
    return lines, links


def history_lines(data, since, now):
    lines = []
    events = data["events"]
    if len(events)>=timeline.MAX_EVENTS and events[0][0]>since:
        lines.append("History truncated · earlier events may be missing")
    recent = [e for e in events if since <= e[0] <= now]
    lines.append("Since last briefing · T for project history")
    if not recent:
        lines.append("No changes recorded in this interval")
    for stamp, project, source, kind, ref in reversed(recent[-80:]):
        step = recovery(kind,policy.NEXT.get(kind,"T inspect history"))
        lines.append(f"{when(stamp)} · {clean(project)} · {clean(source)} {clean(kind)} #{clean(ref)} · {step}")
    if len(recent)>80:
        lines.append("T · "+str(len(recent)-80)+" more observations")
    return lines


def report(now, since, state, data, plans, peers):
    view = policy.view(state,now)
    lines = ["Ivy · "+when(since)+" to "+when(now)+" · Zurich"]
    lines.extend(coverage_lines(view,state,data))
    inbox, links = inbox_lines(view)
    lines.extend(inbox)
    if peers:
        lines.append("M · "+str(peers)+" peer questions held for you")
    lines.extend(plans)
    lines.extend(history_lines(data,since,now))
    return dict(text="\n".join(lines),links=links,since=str(since))


def visit(since=None):
    import planning
    with lock("briefing.lock"):
        if read("receiver.json",None):
            return dict(text="Open Bridge on the Mini for project history · i for paired alerts",links=[],since="")
        now = int(time.time())
        if since is None:
            since = read("last-visit.json",now-86400)
        since = min(now,max(0,int(since)))
        with transaction(readonly=True) as state:
            data = timeline.history()
        peers = sum(p["state"]=="held" for p in read("peer.json",[]))
        result = report(now,since,state,data,planning.summary(now),peers)
        # Include the boundary second on the next visit. Late samples must not disappear.
        save("last-visit.json",now)
        return result


def main(argv):
    parser = argparse.ArgumentParser(prog="bridge_blood briefing")
    parser.add_argument("--json",action="store_true")
    parser.add_argument("since",type=int,nargs="?",help="Start time in Unix seconds")
    opts = parser.parse_args(argv)
    result = visit(opts.since)
    print(json.dumps(result) if opts.json else result["text"])
