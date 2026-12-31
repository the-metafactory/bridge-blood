"""Bridge monitoring and restricted receiver entry point."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collector
import feed
import health
import timeline
import priorities
import policy
import service
import workspace
from storage import ROOT, lock, prepare, read, save, save_view, transaction


def sync_receiver(receiver):
    if not receiver["enabled"]:
        return None
    try:
        current = feed.inbox()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        cached = read("view.json", {})
        message = str(error) if isinstance(error,feed.VersionMismatch) else "Receiver offline · cached"
        cached.update(banner=message,fresh=False)
        save("view.json", cached)
        raise
    return current if receiver["notify"] else None


def sample_mini():
    # The outer sample lock also guards enable, pause and disable.
    with transaction() as state:
        if not state["enabled"] or state["paused"]:
            return None
        cursor, sampled = state["cursor"], state["sampled"]
        interval = state.get("sampleInterval", 55)
    if not 0 <= time.time()-sampled < interval:
        try:
            sample, cursor = collector.collect(cursor)
        except (OSError, ValueError, subprocess.SubprocessError):
            with transaction(int(time.time())) as state:
                policy.mark_failed(state)
            return None
        now = int(time.time())
        with transaction(now) as state:
            policy.reconcile(state, sample, now)
            state["cursor"] = cursor
            health.update(state, [collector.source_health(s) for s in sample["sources"]], now)
        timeline.best_effort(timeline.capture, sample, now)
    return feed.inbox()


def tick():
    with lock("sample.lock", wait=False):
        service.late_receipt()
        receiver = read("receiver.json", None)
        current = sync_receiver(receiver) if receiver else sample_mini()
        if current:
            if not receiver and current["fresh"]:
                import planning
                timeline.best_effort(planning.tick, int(time.time()))
            service.present(current, int(time.time()))


def print_inbox(snapshot, brief=False):
    if not snapshot["fresh"]:
        print("Monitor inactive or stale · evidence may be outdated")
    rows = [row for row in snapshot["rows"] if not brief or row["ref"] in snapshot["brief"]]
    if not rows:
        print("No current items in this view.")
    for row in rows:
        print(policy.clean(row["label"],300), "·", policy.clean(row["next"]), "\n ", row["ref"])


def device_key(name="device"):
    if not (ROOT/name).exists():
        subprocess.run(["/usr/bin/ssh-keygen","-q","-t","ed25519","-N","","-C","BridgeReceiver" if name=="device" else "BridgeWorkspace",
                        "-f",ROOT/name],check=True)
    print((ROOT/(name+".pub")).read_text().strip())


def collect_status(receiver):
    now = int(time.time())
    receipt = read("presentation.json", {})
    status = dict(role="receiver" if receiver else "mini", installed=service.PLIST.exists(),
                  presentation=receipt.get("status","not requested"),
                  lastNotificationAttempt=receipt.get("at",0),
                  lastDeliveryConfirmed=receipt.get("confirmed",0))
    if status["presentation"] == "permission denied":
        status["notificationHelp"] = "System Settings → Notifications → Bridge Ivy → Allow Notifications"
    elif status["presentation"] == "accepted":
        status["notificationHelp"] = "Accepted by macOS. Delivery unconfirmed. Check Notification Center and Focus."
    elif status["presentation"] in ("delivery failed", "delivery unknown", "permission or delivery unknown"):
        status["notificationHelp"] = "Check the Bridge Ivy helper and macOS notification settings"
    panel = read("view.json", {})
    status["build"] = health.build()
    if receiver:
        status.update(receiver)
        status["peers"] = [dict(seen=panel.get("updated", 0), build=panel.get("peerBuild", ""))]
    else:
        with transaction(readonly=True) as state:
            status["coverage"] = state.get("coverage",[])
            status.update({k:state[k] for k in ("enabled","paused","sampled","notify","devices")})
            status["peers"] = [dict(seen=at, build=state.get("builds", {}).get(device, ""))
                               for device, at in state["devices"].items()]
    status.update(lastSync=panel.get("updated",0), banner=panel.get("banner","No sample"),
                  stale=not panel.get("fresh") or not policy.is_fresh(panel.get("updated",0),now))
    return status


def set_enrollment(name, args, receiver):
    if receiver or not re.fullmatch(feed.DEVICE,args.device):
        raise ValueError("Invalid device")
    with transaction() as state:
        state.get("builds", {}).pop(args.device, None)
        if name == "enroll":
            state["devices"][args.device] = 0
        else:
            state["devices"].pop(args.device, None)


def update_receiver(name, args, receiver):
    if name in ("disable","pause","resume"):
        receiver["enabled"] = name == "resume"
    if name == "notifications":
        receiver["notify"] = args.mode == "on"
    save("receiver.json",receiver)


def update_mini(name, args):
    with transaction() as state:
        if name in ("enable","disable"):
            state.update(enabled=name=="enable",paused=False,sampled=0,baseline=int(time.time()))
        if name in ("pause","resume"):
            state.update(paused=name=="pause",sampled=0)
        if name == "notifications":
            state["notify"] = args.mode == "on"


def workspace_key(server):
    server = str(uuid.UUID(server))
    with lock("sample.lock"):
        receiver = read("receiver.json", {})
        if not receiver.get("host"):
            raise ValueError("Pair the receiver first")
        device_key("workspace")
        save("receiver.json",dict(receiver,workspace=server))


def show_project_report(name, project):
    data = timeline.history()
    with transaction(readonly=True) as state:
        sampled = state["sampled"]
    if not data.get("sampled") or data["sampled"] < sampled:
        print("Project history incomplete · awaiting a successful monitor sample")
    for path in data.get("missing", []):
        print("Git history unavailable ·", path)
    if name == "timeline":
        return timeline.show(data, project)
    for line in priorities.recommend(state, data, timeline.config()["edges"], project, int(time.time())):
        print(line)


def control(args):
    name = args.command
    if name == "preview":
        state = policy.initial()
        state["enabled"] = True
        sample, _ = collector.collect()
        now = int(time.time())
        policy.reconcile(state, sample, now)
        return print_inbox(policy.view(state,now))
    prepare()
    if name == "tick":
        return tick()
    if name == "feed":
        return feed.forced(args.device)
    receiver = read("receiver.json", None)
    if name in ("track","untrack","depends","undepend","timeline","ivy"):
        if name in ("timeline","ivy"):
            if receiver:
                return print("Open Bridge on the Mini for project history and Ivy priorities")
            return show_project_report(name, args.project)
        if receiver:
            raise ValueError("Project history is local to the Mini")
        return timeline.configure(args)
    if name == "accept":
        return workspace.accept(args.device,args.server,int(time.time()))
    if name == "connect":
        return workspace.connect(args.ref)
    if name == "workspace-key":
        return workspace_key(args.server)
    if name == "device-key":
        return device_key()
    if name == "health":
        return health.report(collect_status(receiver))
    if name == "status":
        return print(json.dumps(collect_status(receiver), indent=2))
    if name in ("enroll","revoke"):
        return set_enrollment(name,args,receiver)
    if name == "receive":
        feed.exchange(args.host, dict(action="pull"))
        prior = receiver or {}
        receiver = dict(prior, enabled=True) if prior.get("host")==args.host else dict(host=args.host, enabled=True, notify=False)
    if name == "enable" and (receiver or os.getenv("BRIDGE_LOCAL_ROLE") != "mini"):
        raise ValueError("Set BRIDGE_LOCAL_ROLE=mini on the confirmed Mini only")
    if name == "notifications" and args.mode == "on":
        service.helper()
        result = service.native(0,0)
        print(result)
        save("presentation.json", dict(read("presentation.json",{}),status=result))
    with lock("sample.lock"):
        if receiver:
            update_receiver(name,args,receiver)
        else:
            update_mini(name,args)
        if name in ("pause","disable"):
            save_view("Monitor paused" if name == "pause" else "Monitor disabled",int(time.time()))
    if name in ("enable","receive","disable"):
        service.agent(name != "disable")


def main():
    os.umask(0o077)
    if sys.argv[1:2] == ["peer"]:
        if (os.getenv("BRIDGE_DEMO") == "1" or os.getenv("BRIDGE_INSTANCE")) and sys.argv[2:] not in (["--help"], ["-h"]):
            print("Peer commands require a live terminal outside a paired Bridge workspace.", file=sys.stderr)
            sys.exit(2)
        import peer
        return peer.main(sys.argv[2:])
    if os.getenv("BRIDGE_DEMO") == "1":
        raise ValueError("Monitoring is unavailable in demos")
    if sys.argv[1:2] in (["plan"],["briefing"]) and os.getenv("BRIDGE_INSTANCE"):
        raise ValueError("Use a live standalone Bridge terminal")
    if sys.argv[1:2] == ["plan"]:
        import planning
        prepare()
        if read("receiver.json",None):
            raise ValueError("Manage assignments and routines on the Mini")
        return planning.main(sys.argv[2:])
    if sys.argv[1:2] == ["briefing"]:
        import briefing
        parser = argparse.ArgumentParser(prog="bridge_blood briefing")
        parser.add_argument("--json",action="store_true")
        parser.add_argument("since",type=int,nargs="?",help="Start time in Unix seconds")
        opts = parser.parse_args(sys.argv[2:])
        result = briefing.visit(opts.since)
        print(json.dumps(result) if opts.json else result["text"])
        return
    if sys.argv[1:2] == ["insights"]:
        import insights
        return insights.main(sys.argv[2:])
    parser = argparse.ArgumentParser(prog="bridge_blood")
    commands = parser.add_subparsers(dest="topic",required=True)
    monitor = commands.add_parser("monitor").add_subparsers(dest="command",required=True)
    for name in ("enable","disable","pause","resume","status","health","tick","device-key"):
        monitor.add_parser(name)
    for name in ("timeline","ivy"):
        monitor.add_parser(name).add_argument("--project", default="")
    for name in ("track","untrack","depends","undepend"):
        project = monitor.add_parser(name)
        project.add_argument("project")
        if name in ("depends","undepend"):
            project.add_argument("dependency")
    monitor.add_parser("preview").add_argument("--once",action="store_true")
    monitor.add_parser("notifications").add_argument("mode",choices=["on","off"])
    monitor.add_parser("workspace-key").add_argument("server")
    monitor.add_parser("connect").add_argument("ref")
    accept = monitor.add_parser("accept")
    accept.add_argument("device")
    accept.add_argument("server")
    monitor.add_parser("receive").add_argument("host")
    for name in ("enroll","revoke","feed"):
        monitor.add_parser(name).add_argument("device")
    inbox = commands.add_parser("inbox")
    inbox.add_argument("action", nargs="?",default="pull",choices=["ack","snooze","archive","pull"])
    inbox.add_argument("ref",nargs="?")
    inbox.add_argument("--brief",action="store_true")
    inbox.add_argument("--json",action="store_true")
    args = parser.parse_args()
    if args.topic == "monitor":
        return control(args)
    prepare()
    result = feed.inbox(args.action,args.ref)
    if args.json:
        print(json.dumps(result))
    else:
        print_inbox(result,args.brief)


if __name__ == "__main__":
    try:
        main()
    except feed.VersionMismatch as error:
        print(error,file=sys.stderr)
        sys.exit(65)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print("Bridge monitor:", str(error) if isinstance(error,ValueError) else type(error).__name__,
              file=sys.stderr)
        sys.exit(1)
