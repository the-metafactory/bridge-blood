import json
import os
from pathlib import Path
import signal
import subprocess
import time

from policy import unchecked, verified_question_check

BINARY = Path(__file__).resolve().parents[1]/"bridge_blood"


def run(args, timeout):
    # Kill the whole sample, including any source probes, at its deadline.
    with subprocess.Popen([BINARY, *args], cwd=BINARY.parent, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, start_new_session=True) as proc:
        try:
            data = proc.communicate(timeout=timeout)[0]
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            raise
        if proc.returncode or len(data) > 8*1024*1024:
            raise ValueError("Sample unavailable")
        return json.loads(data)


def source_health(src):
    rows = src["rows"]
    health = dict(source=src["source"], host=src["host"], role=src.get("role"), coverage=src["coverage"],
                  message=src.get("message",""), count=len(rows), checked=sum(r["checked"] for r in rows))
    if src["coverage"] == "unavailable":
        health["next"] = "Check source connectivity and server identity"
    elif src["source"] == "rex":
        health.update(inventoryComplete=src.get("inventoryComplete",False),
                      missingProcess=sum(not r["pid"] for r in rows),
                      missingStatus=sum(bool(r["pid"]) and r["state"] == "limited" for r in rows),
                      eligible=sum(r["eligible"] for r in rows),
                      unchecked=sum(unchecked(r) for r in rows))
        if health["unchecked"]:
            health["next"] = "Check the Rex question detector on this host"
        elif not health["inventoryComplete"]:
            health["next"] = "Check the Rex session and block inventory"
        elif health["missingProcess"] or health["missingStatus"]:
            health["next"] = "Inspect foreground ownership and program status reports"
    elif src["source"] == "ranger":
        health["externalWait"] = sum(r["state"] == "waiting" for r in rows)
        if src["coverage"] == "partial":
            health["next"] = "Check Ranger live work v1 and attempt ownership"
    elif src["source"] == "soma" and src["coverage"] == "partial":
        health["next"] = "Session metadata only. Confirm outcomes in Rex or Ranger"
    return health


def observation(row):
    return row["id"], row["session"], row["pid"], row["at"], row["status"]


def supersedes(old, src):
    if old["coverage"] != "partial" or src["coverage"] != "ready":
        return False
    refreshed = {observation(r):r for r in src["rows"] if r["status"]}
    for row in old["rows"]:
        if not row["status"]:
            continue
        new = refreshed.get(observation(row))
        if not new or (row["question"] and not new["question"]):
            return False
        if verified_question_check(row) and not verified_question_check(new):
            return False
    return True


def retry_sources(sources):
    # A cold connection can miss the dashboard's short deadline. Keep verified
    # results and only fill missing evidence from the same source and role.
    def key(src):
        return src["host"], src["source"], src.get("role")
    missing = {key(s): s for s in sources if s["coverage"] == "unavailable" or
               (s["source"] == "rex" and (s["coverage"] != "ready" or any(map(unchecked,s["rows"]))))}
    if not missing:
        return
    try:
        retry = run(["monitor-sample","read"], 15)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return
    for src in retry["sources"]:
        old = missing.pop(key(src), None)
        if not old or src["coverage"] == "unavailable":
            continue
        if old["coverage"] == "unavailable":
            old.update(src)
            continue
        if not old.get("server") or old["server"] != src.get("server"):
            continue
        # Repair transient process/status probe failures with a coherent inventory.
        # Don't lose confirmed reports or combine two turns from a reused pane.
        if supersedes(old, src):
            old.update(src)
            continue
        verified = {observation(r):r for r in src["rows"] if verified_question_check(r)}
        for row in old["rows"]:
            if unchecked(row) and observation(row) in verified:
                row.update(verified[observation(row)])


def collect(cursor=None):
    start = time.monotonic()
    sample = run(["monitor-sample", "read"], 40)
    if cursor is None:
        return sample, ""
    if time.monotonic()-start < 25:
        retry_sources(sample["sources"])
    pending = sorted(x["id"] for x in sample["records"] if x["pendingReply"])
    ordered = [x for x in pending if x > cursor] + [x for x in pending if x <= cursor]
    for rid in ordered[:3]:
        remaining = 45 - (time.monotonic() - start)
        if remaining < 1:
            break
        cursor = rid
        try:
            observed = run(["monitor-sample",rid], min(8,remaining))
            for index, record in enumerate(sample["records"]):
                if record["id"] == rid:
                    sample["records"][index] = observed["record"]
                    break
            if not observed["checked"]:
                sample["tracking"] = False
        except (ValueError, OSError, subprocess.TimeoutExpired):
            sample["tracking"] = False
    return sample, cursor
