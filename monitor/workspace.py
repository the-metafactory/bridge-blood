"""A separate interactive SSH capability. Never reuse the notification key."""
import os
import re
import uuid

import feed
import policy
from collector import BINARY
from storage import ROOT, read, transaction


NOT_CONFIGURED = 78  # workspace_not_configured() in monitor.blood


def terminal():
    if not os.isatty(0) or not os.isatty(1):
        raise ValueError("Interactive terminal required")


def connect(ref):
    terminal()
    receiver = read("receiver.json", {})
    host = receiver.get("host", "")
    server = receiver.get("workspace", "")
    if not (receiver.get("enabled") and re.fullmatch(feed.REF, ref) and
            re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,200}", host) and
            server and str(uuid.UUID(server)) == server):
        raise SystemExit(NOT_CONFIGURED)
    key = ROOT/"workspace"
    if not key.is_file():
        raise SystemExit(NOT_CONFIGURED)
    os.execv("/usr/bin/ssh", ["ssh", "-F", "/dev/null", "-t", "-e", "none", "-a", "-x",
             "-oBatchMode=yes", "-oConnectTimeout=8", "-oStrictHostKeyChecking=yes",
             "-oClearAllForwardings=yes", "-oIdentitiesOnly=yes", "-oIdentityAgent=none",
             "-i", str(key), "--", host, "bridge-open", server, ref])


def accept(device, server, now):
    terminal()
    command = os.getenv("SSH_ORIGINAL_COMMAND", "")
    match = re.fullmatch(r"bridge-open " + re.escape(server) + r" (" + feed.REF + ")", command)
    if not match or not re.fullmatch(feed.DEVICE, device) or str(uuid.UUID(server)) != server:
        raise ValueError("Only a pinned Bridge alert is available")
    ref = match.group(1)
    with transaction(now) as state:
        panel = policy.view(state, now, remote=True)
        if (device not in state["devices"] or not panel["fresh"] or
                not any(r["ref"] == ref and r["link"]["page"] == "mini" for r in panel["rows"])):
            raise ValueError("Revoked device or outdated alert")
    env = {k:os.environ[k] for k in ("HOME","USER","LOGNAME","TERM","TMPDIR","LANG") if k in os.environ}
    env.update(PATH=os.path.expanduser("~/bin") + ":" + os.path.expanduser("~/.local/bin") + ":/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin",
               BRIDGE_LOCAL_ROLE="mini")
    os.chdir(BINARY.parent)
    os.execve(BINARY, [str(BINARY), "remote-start", server, ref], env)
