import json
import os
from pathlib import Path
import signal
import subprocess
import time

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


def unchecked(row):
    return row["eligible"] and not (row["checked"] or row["question"])


def retry_rex(sources):
    # A cold connection can miss the dashboard's short deadline. Keep verified
    # results, filling only missing Rex evidence within the sample budget.
    missing = {s["host"]:s for s in sources if s["source"] == "rex" and
               (s["coverage"] == "unavailable" or any(map(unchecked,s["rows"])))}
    if not missing:
        return
    try:
        retry = run(["monitor-sample","read"], 15)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return
    for src in retry["sources"]:
        old = missing.get(src["host"])
        if not old or src["source"] != "rex" or src["coverage"] == "unavailable":
            continue
        if old["coverage"] == "unavailable":
            old.update(src)
            continue
        verified = {r["id"]:r for r in src["rows"] if r["checked"] or r["question"]}
        for row in old["rows"]:
            if unchecked(row) and row["id"] in verified:
                row.update(verified[row["id"]])


def collect(cursor=None):
    start = time.monotonic()
    sample = run(["monitor-sample", "read"], 40)
    if cursor is None:
        return sample, ""
    if time.monotonic()-start < 25:
        retry_rex(sample["sources"])
    pending = sorted(x["id"] for x in sample["records"] if x["kind"] == "reply"
                     and x["progress"] in ("queued","active","consumed","uncertain"))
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
