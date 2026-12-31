"""Receiver capabilities: read redacted alerts, acknowledge, snooze, archive."""
import json
import re
import subprocess
import sys
import time
import uuid

import timeline
import health
import policy
from storage import ROOT, read, transaction, publish

DEVICE = r"[a-f0-9]{32}"
REF = DEVICE + r"\.[1-9][0-9]{0,8}"


PROTOCOL = 1


class VersionMismatch(ValueError):
    def __init__(self):
        super().__init__("Feed version mismatch. Update Bridge on both Macs.")


def check_version(data):
    if not isinstance(data,dict) or data.get("protocol") != PROTOCOL:
        raise VersionMismatch()


def validate(request):
    if request == {"action": "pull"}:
        return
    if set(request) != {"action","ref","nonce"} or request["action"] not in ("ack","snooze","archive"):
        raise ValueError("Invalid action")
    if not re.fullmatch(REF, request["ref"]) or not re.fullmatch(DEVICE, request["nonce"]):
        raise ValueError("Invalid reference")


def take_build(device, request):
    build = ""
    if device and request.get("action") == "pull" and "build" in request:
        build = request.pop("build")
        if not health.valid(build):
            raise ValueError("Invalid build")
    return build


def serve(device, request, now):
    request = request.copy()
    build = take_build(device, request)
    validate(request)
    pull = request["action"] == "pull"
    changed = False
    refresh = now if not device or not pull else None
    with transaction(refresh) as state:
        if device and device not in state["devices"]:
            raise ValueError("Unpaired device")
        if device:
            state["devices"][device] = now
            if pull:
                state.setdefault("builds", {})[device] = build
        if not pull:
            if not policy.view(state, now)["fresh"]:
                raise ValueError("Monitor unavailable")
            changed = request["nonce"] not in state["actions"]
            policy.apply(state, request, now)
        result = policy.view(state, now, remote=bool(device))
    if changed:
        item = state["incidents"][request["ref"].split(".")[0]]
        timeline.best_effort(timeline.action, item, request, now)
    return result


def forced(device):
    import os
    import signal
    if os.getenv("SSH_ORIGINAL_COMMAND") or not re.fullmatch(DEVICE, device):
        raise ValueError("Only the Bridge feed is available")
    signal.alarm(8)
    raw = sys.stdin.buffer.readline(1025)
    if len(raw) > 1024 or not raw.endswith(b"\n"):
        raise ValueError("Invalid request")
    request = json.loads(raw)
    check_version(request)
    del request["protocol"]
    result = serve(device, request, int(time.time()))
    print(json.dumps(dict(result, protocol=PROTOCOL, build=health.build())))


def exchange(host, request):
    validate(request)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,200}", host):
        raise ValueError("Expected a verified Mini hostname")
    args = ["/usr/bin/ssh", "-F", "/dev/null", "-T", "-a", "-x", "-oBatchMode=yes",
            "-oConnectTimeout=5", "-oStrictHostKeyChecking=yes", "-oClearAllForwardings=yes",
            "-oIdentitiesOnly=yes", "-oIdentityAgent=none", "-i", str(ROOT/"device"), "--", host]
    payload = dict(request, protocol=PROTOCOL)
    if request["action"] == "pull" and health.valid(read("view.json", {}).get("peerBuild")):
        local = health.build()
        if local:
            payload["build"] = local
    response = subprocess.run(args, input=json.dumps(payload)+"\n", text=True, capture_output=True,
                         timeout=10)
    if response.returncode == 65:
        raise VersionMismatch()
    response.check_returncode()
    raw = response.stdout
    if len(raw) > 4*1024*1024:
        raise ValueError("Oversize feed")
    result = json.loads(raw)
    check_version(result)
    for field in ("rows","pending","brief"):
        if not isinstance(result.get(field), list):
            raise ValueError("Invalid feed")
    if type(result.get("dailyUntil",0)) is not int:
        raise ValueError("Invalid briefing expiry")
    report = result.get("daily", [])
    if not isinstance(report, list) or len(report) > 50 or any(not isinstance(s,str) for s in report):
        raise ValueError("Invalid daily briefing")
    result["daily"] = [policy.clean(line,320) for line in report]
    for row in result["rows"]:
        if not re.fullmatch(REF,row["ref"]):
            raise ValueError("Invalid alert reference")
        link = row.get("link", {})
        if link.get("source") == "rex" and link.get("page") in ("task","coverage"):
            row["link"] = policy.redact_link(link)
        else:
            row["link"] = dict(page="mini")
        row["label"] = policy.clean(row["label"],300)
        row["next"] = policy.clean(row["next"])
    if any(not re.fullmatch(REF,ref) for ref in result["pending"] + result["brief"]):
        raise ValueError("Invalid presentation reference")
    return result


def inbox(action="pull", ref=None):
    request = dict(action=action)
    if ref:
        request.update(ref=ref, nonce=uuid.uuid4().hex)
    config = read("receiver.json", None)
    if not config:
        return serve("", request, int(time.time()))
    result = exchange(config["host"], request)
    publish(result, int(time.time()))
    return result
