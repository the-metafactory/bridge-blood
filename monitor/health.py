"""Local diagnostics. Only opaque build identifiers travel over the feed."""
import hashlib
from pathlib import Path
import re
import time

from policy import clean


def build():
    root = Path(__file__).resolve().parent.parent
    digest = hashlib.sha256()
    try:
        for path in [root/"bridge_blood", *sorted(root.glob("monitor/*.py")),
                     *sorted(root.glob("monitor/*.swift")), *sorted(root.glob("rex/*.lua"))]:
            digest.update(str(path.relative_to(root)).encode())
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    except OSError:
        return ""
    return digest.hexdigest()[:16]


def valid(value):
    return isinstance(value, str) and bool(re.fullmatch("[a-f0-9]{16}", value))


def update(state, rows, now):
    previous = {(s["host"], s["source"], s.get("role")): s for s in state.get("coverage", [])}
    delay = 55
    for row in rows:
        prior = previous.get((row["host"], row["source"], row.get("role")), {})
        row["lastReady"] = now if row["coverage"] == "ready" else prior.get("lastReady", 0)
        if row["coverage"] == "unavailable":
            row["retry"] = min(55, prior.get("retry", 0)*2 or 15)
            delay = min(delay, row["retry"])
    state.update(coverage=rows, sampleInterval=delay)


def report(status):
    now = int(time.time())
    def age(at):
        return f"{now-at}s ago" if 0 < at <= now else "unknown"

    local = status["build"]
    print(status["role"], local or "build unknown", "·", "enabled" if status["enabled"] else "disabled",
          "·", "paused" if status.get("paused") else "stale" if status["stale"] else "fresh")
    print("Last sync", age(status["lastSync"]), "·", status["banner"])
    print("Notifications", "on" if status["notify"] else "off", "·", status["presentation"])
    if "notificationHelp" in status:
        print(status["notificationHelp"])
    for index, peer in enumerate(status["peers"], 1):
        other = peer["build"]
        match = "unknown" if not (local and valid(other)) else "match" if local == other else "different · update both installations"
        print("Peer", index, "· last seen", age(peer["seen"]), "· build", match)
    for row in status.get("coverage", []):
        print(clean(row["host"]), row["source"], "·", row["coverage"], "·", row["count"],
              "rows ·", row["checked"], "checked · last ready", age(row.get("lastReady", 0)))
        if row.get("missingStatus"):
            print(row["missingStatus"], "missing status")
        if row.get("retry"):
            print("Automatic reconnect interval", row["retry"], "seconds")
        if row.get("next"):
            print(clean(row["next"]))
    if not status.get("coverage"):
        print("Check source details on the Mini" if status["role"] == "receiver" else "No source sample available")
