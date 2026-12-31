"""Pure incident transitions. Times are UTC seconds except source evidence (ms)."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import hashlib
import json
import uuid
from itertools import chain

import daily
import supervision

ZONE = ZoneInfo("Europe/Zurich")
START_HOUR, END_HOUR = 8, 18
EVENING = (17, 30)
URGENT = {"question", "failure", "decision"}
# These describe a live subject. Outcomes such as a failure outlive their pane.
NEEDS_SUBJECT = {"question", "decision", "notice", "silent", "gap"}
LABEL = {
    "disconnected": "Rex agent disconnected",
    "question": "Unanswered question", "failure": "Failure", "decision": "Decision needed",
    "ready": "Review ready", "overdue": "Review overdue", "finished": "Work completed",
    "silent": "No update for 30m", "uncertain": "Delivery uncertain",
    "notice": "Worker notice", "gap": "Coverage gap", "interrupted": "Turn interrupted",
}
NEXT = {
    "disconnected": "Check Rex coverage and the worker session",
    "question": "Inspect the turn before replying", "failure": "Check evidence before retrying",
    "decision": "Inspect the decision", "ready": "Read and verify the report",
    "overdue": "Check the Rex reviewer", "silent": "Check worker activity",
    "uncertain": "Inspect receipt before resending", "gap": "Check source coverage",
    "interrupted": "Inspect the interrupted turn", "notice": "Check worker ownership",
}


def briefing_step(kind, fallback=None):
    return {
        "interrupted": "Interrupted · u check follow-ups and current owner before resuming in Rex",
        "disconnected": "Disconnected · H check coverage, then check the original pane before restarting",
        "uncertain": "Delivery uncertain · u reconcile the receipt in Rex before retrying",
        "silent": "Quiet · inspect the last turn in Rex before acting",
        "gap": "H check coverage before relying on this interval",
    }.get(kind, fallback or NEXT.get(kind,"T inspect history"))


def guidance(kind):
    return NEXT.get(kind, "Inspect follow-ups")


STALE_AFTER = 150


def is_fresh(at, now):
    return at > 0 and 0 <= now-at <= STALE_AFTER


def clean(value, limit=120):
    return " ".join("".join(c if c.isprintable() else " " for c in value).split())[:limit]


def local(now):
    return datetime.fromtimestamp(now, ZONE)


def daytime(now):
    return START_HOUR <= local(now).hour < END_HOUR


def token(*parts):
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


def initial():
    return dict(version=1, sampled=0, incidents={}, watermarks={}, cursor="", digest={},
                actions={}, devices={}, paused=False, enabled=False, notify=False, failed=False,
                baseline=None, slot="", briefed=0, coverage=[])


def source_flow(row, now):
    status = row["status"]
    if row["question"]:
        return "question"
    if status in ("error", "failed"):
        return "failure"
    if row["state"] == "waiting":
        return ""
    if status == "blocked" or (row["state"] == "decision" and row["attempt"] and status):
        return "decision"
    if row["notice"]:
        return "notice"
    if (row["state"] == "working" or row.get("active")) and 0 < row["at"] <= (now-1800)*1000:
        return "silent"
    if status == "done":
        return "finished"
    return ""


def record_flow(record, now):
    p = record["progress"]
    if p == "failed":
        return "failure"
    if p == "interrupted":
        return "interrupted"
    if p == "verified":
        return ""
    if record["kind"] == "review":
        if record["report"]:
            return "ready"
        if record["at"] <= (now-86400)*1000:
            return "overdue"
    if p == "uncertain":
        return "uncertain"
    return "finished" if p == "returned" else ""


def verified_question_check(row):
    return row["checked"] or row["question"]


def unchecked(row):
    return row["eligible"] and not verified_question_check(row)


def after_baseline(kind, at_ms, baseline):
    return "" if kind == "finished" and at_ms <= baseline*1000 else kind


def facts(sample, now, baseline):
    """A missing subject has no fact. Explicit empty condition means a verified clear."""
    for src in sample["sources"]:
        host, source = src["host"], src["source"]
        name = clean(host + " · " + source)
        location = dict(source=source, host=host, laptop=src.get("role") == "laptop", label=src.get("label",""))
        yield (token(host, source, "coverage"), "gap" if src["coverage"] != "ready" else "",
               "", name, dict(location, page="coverage", detail=clean(src.get("message","")), offline=src["coverage"] == "unavailable"))
        if src["coverage"] == "unavailable":
            continue
        for r in src["rows"]:
            if source == "soma" or r["at"] > now*1000:
                continue
            key = token(host, source, r["id"])
            title = name + " · " + clean(r["title"])
            link = dict(location, page="task", project=r.get("project",""), id=r["id"], attempt=r["attempt"], session=r["session"],
                        pid=r["pid"], at=r["at"], status=r["status"], question=r["question"],
                        notice=r.get("noticeStatus",""))
            if r["eligible"]:
                missing = unchecked(r)
                yield token(key, "detector"), "gap" if missing else "", "", title, link
                if missing:
                    continue
            elif source == "rex" and r["status"]:
                yield token(key, "detector"), "", "", title, link
            if not r["status"] and not r["notice"] and r["state"] != "working":
                continue
            # The checked Rex timestamp is the exact turn token supplied to the detector.
            occurrence = r["attempt"] or token(r["session"], r["pid"], r["at"])
            kind = after_baseline(source_flow(r, now),r["at"],baseline)
            yield key, kind, occurrence, title, link
    yield token("tracking"), "" if sample["tracking"] else "gap", "", "Private tracking records", dict(page="tracking")
    for record in sample["records"]:
        rid = record["id"]
        kind = after_baseline(record_flow(record, now),record.get("finished",0),baseline)
        yield token("follow", rid), kind, rid, record["kind"] + " · " + rid, dict(page="record", id=rid, project=record.get("project",""))


def unmuted(item, now):
    return not item["ack"] and item["until"] <= now


def due(item, now):
    return item["open"] and item["known"] and unmuted(item, now) and item["kind"] in URGENT


def mark_failed(state):
    state["failed"] = True
    state["coverage"] = []
    for item in state["incidents"].values():
        if item["open"]:
            item["known"] = False


def advance_reminder(item, previous, now):
    if due(item, now) and previous and 0 < now-previous <= 120 and daytime(now) and daytime(previous):
        item["elapsed"] += now - max(previous, item["until"])
        if item["elapsed"] >= 1800 and not item["reminded"]:
            item["generation"] += 1
            item["reminded"] = True


def expire(items, matched, now):
    for ident, item in list(items.items()):
        if item["open"] and ident not in matched:
            item["known"] = False
        if item["open"] and item["kind"] == "finished" and now-item["opened"] > 86400:
            item.update(open=False, changed=now)
        if not item["open"] and now-item["changed"] > 30*86400:
            del items[ident]


def ranger_node(link):
    if link.get("source") != "ranger" or link.get("page") != "task":
        return None
    try:
        parts = json.loads(link["id"])
    except (ValueError, KeyError, TypeError):
        return None
    if isinstance(parts, list) and len(parts) in (3, 4) and all(isinstance(p, str) and p for p in parts):
        return link["host"], parts[1], parts[2]


def retire(state, item, now):
    item.update(open=False, changed=now)
    # Alert again if the same evidence returns.
    state["watermarks"].pop(item["subject"], None)


def close_missing(state, sample, now):
    """Only a complete reading without the subject proves that it is gone."""
    complete = {(s["host"], s["source"]): {r["id"] for r in s["rows"]}
                for s in sample["sources"] if s["coverage"] == "ready"}
    for item in state["incidents"].values():
        link = item.get("link", {})
        if not item["open"] or item["kind"] not in NEEDS_SUBJECT or link.get("page") != "task":
            continue
        present = complete.get((link["host"], link["source"]))
        if present is not None and link["id"] not in present:
            retire(state, item, now)


WATCH_TTL = 86400
MISS_DELAY = 55
WATCHED = {"working", "blocked"}


def current_report(row, now):
    return bool(row["status"]) and 0 < row["at"] <= now*1000


def watch_scope(src):
    # Labels can be reassigned. Never compare two different Rex servers.
    return token(src["host"], src.get("label", ""), src["server"])


def record_watches(watches, sample, now):
    current = {}
    for src in sample["sources"]:
        if src["source"] != "rex" or src["coverage"] == "unavailable" or not src.get("server"):
            continue
        scope = watch_scope(src)
        rows = {r["id"]: r for r in src["rows"]}
        current[scope] = src, rows
        for row in rows.values():
            if row["status"] not in WATCHED or not row["pid"] or not current_report(row, now):
                continue
            key = token(scope, row["id"], row["pid"])
            watches[key] = dict(scope=scope, pane=row["id"], pid=row["pid"],
                                seen=now, title=clean(row["title"]))

    return current


def agent_facts(state, sample, now):
    """Two consecutive inventories must agree before reporting a lost worker."""
    watches = state.setdefault("agents", {})
    current = record_watches(watches, sample, now)
    for key, watch in list(watches.items()):
        subject = token("disconnect", key)
        if now-watch["seen"] >= WATCH_TTL:
            del watches[key]
            yield subject, "", "", "", {}
            continue
        src, rows = current.get(watch["scope"], ({}, {}))
        row = rows.get(watch["pane"])
        if row and row["pid"] == watch["pid"]:
            watch.pop("missing", None)
            if current_report(row, now):
                if row["status"] not in WATCHED:
                    del watches[key]
                yield subject, "", "", "", {}
            continue
        if not src.get("inventoryComplete") or (row and not row["pid"]):
            watch.pop("missing", None)
            continue
        if not is_fresh(state["sampled"], now) or state.get("failed"):
            watch.pop("missing", None)
        since = watch.setdefault("missing", now)
        if now-since < MISS_DELAY:
            continue
        link = dict(page="coverage", host=src["host"], source="rex", laptop=src.get("role") == "laptop",
                    label=src.get("label",""), detail="Previously active process absent from two Rex inventories")
        yield subject, "disconnected", str(watch["seen"]), clean(src["host"]+" · "+watch["title"]), link



def reconcile(state, sample, now):
    previous = state["sampled"]
    items = state["incidents"]
    by_subject = {x["subject"]: x for x in items.values() if x["open"]}
    matched = set()
    if state.get("baseline") is None:
        state["baseline"] = previous or now
    baseline = state["baseline"]
    replacements = {}
    observations = chain(facts(sample, now, baseline), agent_facts(state, sample, now))
    for subject, kind, occurrence, title, link in observations:
        node = ranger_node(link)
        if node and link.get("attempt") and link.get("status"):
            replacements.setdefault(node, {})[link["attempt"]] = link["at"]
        prior = by_subject.get(subject)
        identity = token(subject, kind, occurrence)
        if prior and prior["identity"] != identity:
            prior.update(open=False, changed=now, known=True)
            prior = None
        if not kind:
            state["watermarks"].pop(subject, None)
            continue
        if prior is None:
            if state["watermarks"].get(subject) == identity:
                continue
            state["watermarks"][subject] = identity
            if not previous and kind == "finished":
                continue
            ident = uuid.uuid4().hex
            prior = dict(id=ident, subject=subject, identity=identity, kind=kind, title=title,
                         opened=now, changed=now, known=True, open=True, ack=False,
                         until=0, elapsed=0, generation=1, reminded=False)
            items[ident] = prior
        else:
            advance_reminder(prior, previous, now)
        allowed = unmuted(prior, now) and (link.get("page") != "record" or sample["tracking"])
        supervision.observe(prior, link, previous=previous, now=now,
                            allowed=allowed, stale_after=STALE_AFTER)
        prior.update(known=True, seen=now, link=link, title=title)
        matched.add(prior["id"])
    # Only retire a missing attempt when the same node has a unique successor.
    for item in by_subject.values():
        link = item.get("link", {})
        attempts = replacements.get(ranger_node(link), {})
        if (item["open"] and item["id"] not in matched and len(attempts) == 1
                and link.get("attempt") and link["attempt"] not in attempts
                and link.get("at", -1) > 0):
            if next(iter(attempts.values())) > link["at"]:
                item.update(open=False, changed=now, known=True)
    close_missing(state, sample, now)
    expire(items, matched, now)
    # agent_facts needs the previous failure flag until iteration finishes.
    state["failed"] = False
    state["sampled"] = now
    schedule(state, now, sample)


def digest_window(here):
    midnight = here.replace(hour=0, minute=0, second=0, microsecond=0)
    evening = midnight.replace(hour=EVENING[0], minute=EVENING[1])
    if here >= evening:
        return "evening", midnight, midnight.replace(hour=START_HOUR) + timedelta(days=1)
    return "morning", evening - timedelta(days=1), evening


def schedule(state, now, sample):
    here = local(now)
    if not daytime(now):
        return
    window = digest_window(here)
    slot = window[0]
    key = here.date().isoformat() + "-" + slot
    if state.get("slot") == key:
        return
    since = state.get("briefed", 0)
    rows = [i for i in state["incidents"].values() if i["open"] and unmuted(i, now)
            and (i["changed"] > since or i["kind"] == "gap"
            or (slot == "morning" and i["kind"] in URGENT))]
    report = daily.build(state, sample, here, window, clean=clean, unmuted=unmuted, guidance=guidance)
    state.update(slot=key, briefed=now, digest=dict(key=key, at=now, ids=[i["id"] for i in rows], daily=report))


def apply(state, request, now):
    action, ref, nonce = request["action"], request["ref"], request["nonce"]
    prior = state["actions"].get(nonce)
    if prior:
        if prior != [action, ref]:
            raise ValueError("Conflicting action")
        return
    item = state["incidents"].get(ref.split(".")[0])
    if not item or not item["open"] or reference(item) != ref:
        raise ValueError("Stale alert. Refresh the inbox.")
    if action == "ack":
        item["ack"] = True
    elif action == "snooze":
        item.update(until=now+3600, ack=False, elapsed=0)
    elif action == "archive" and item["kind"] in ("failure", "finished", "interrupted"):
        item["open"] = False
    elif action == "archive" and not item["known"]:
        retire(state, item, now)
    else:
        raise ValueError("Action unavailable")
    item.pop("watchSince", None)
    item["generation"] += 1
    item["changed"] = now
    state["actions"][nonce] = [action, ref]
    if len(state["actions"]) > 2048:
        state["actions"].pop(next(iter(state["actions"])))


def reference(item):
    return item["id"] + "." + str(item["generation"])


def redact_link(link):
    allowed = ("page", "source", "id", "session", "pid", "at", "status", "question")
    return {key: link[key] for key in allowed if key in link}


def destination(item, remote):
    link = item.get("link", {})
    if not remote:
        return link
    # The receiver can resolve its own Rex pane IDs. Mini-only evidence stays local.
    if link.get("laptop") and link.get("source") == "rex":
        return redact_link(link)
    return dict(page="mini")


LANES = ["Blocker", "Follow up", "Check", "Coverage", "Info", "History"]


def group_rows(rows, remote):
    groups = {}
    for group, row in sorted(rows, key=lambda pair: -pair[1]["at"]):
        groups.setdefault((row["lane"], group), []).append(row)
    rows = []
    for (lane, group), related in sorted(groups.items(), key=lambda p: LANES.index(p[0][0])):
        for idx, row in enumerate(related, 1):
            name = "" if remote else " " + clean(group.rsplit("/",1)[-1].strip() if group.startswith("/") else group, 45)
            position = f" {idx}/{len(related)}" if len(related) > 1 else ""
            row["label"] = lane + name + position + " · " + row["label"]
            rows.append(row)
    return rows


def category(item, fresh, now):
    if not fresh or not item["known"] or not unmuted(item, now):
        return "History"
    if item["kind"] in URGENT:
        return "Blocker"
    if item["kind"] == "gap":
        link = item.get("link", {})
        return "Coverage" if link.get("page") == "coverage" and not link.get("offline") else "Check"
    return "Info" if item["kind"] == "finished" else "Check"


def view(state, now, remote=False):
    fresh = state["enabled"] and not state["paused"] and not state.get("failed") and is_fresh(state["sampled"],now)
    rows, pending, brief = [], [], []
    digest = state["digest"]
    for i in state["incidents"].values():
        if not i["open"]:
            continue
        k = i["kind"]
        urgent = fresh and due(i, now)
        if urgent:
            pending.append(reference(i))
        status = "acknowledged" if i["ack"] else ("snoozed to "+local(i["until"]).strftime("%H:%M")
                   if i["until"] > now else "open")
        if not fresh or not i["known"]:
            status += " · unknown"
        if i["id"] in digest.get("ids", []) and unmuted(i, now) and i["known"]:
            brief.append(reference(i))
        detail = "#" + i["id"][:8] + " · "
        if not remote:
            detail += i["title"] + " · "
        label = LABEL[k] + " · " + status + " · " + detail + local(i["seen"]).strftime("%d %b %H:%M")
        link = destination(i, remote)
        if link.get("page") == "mini":
            label += " · on Mini"
        lane = category(i, fresh, now)
        actionable = lane in ("Blocker", "Check")
        suggestion = supervision.intervention(i, actionable)
        next_step = guidance(k)
        if suggestion:
            reason, next_step = suggestion
            label = reason + " · " + label
            if lane == "Check":
                lane = "Follow up"
        original = i.get("link", {})
        project = original.get("project", "")
        group = project if project and project not in ("Unlinked","Unassigned") else " / ".join(
            part for part in (original.get("host"), original.get("source", k)) if part)
        if not remote and original.get("detail"):
            label += " · " + original["detail"]
        rows.append((group, dict(lane=lane, actionable=actionable, ref=reference(i),
                         label=label, kind=k, urgent=urgent, link=link,
                         followUp=bool(suggestion), next=next_step, at=i["opened"])))
    rows = group_rows(rows, remote)
    return dict(rows=rows, pending=pending, sampled=state["sampled"], fresh=fresh, brief=brief,
                dailyUntil=digest.get("daily", {}).get("until", 0),
                daily=digest.get("daily", {}).get("receiver" if remote else "local", []),
                slot=digest.get("key",""), notify=(remote or state["notify"]) and fresh and daytime(now))
