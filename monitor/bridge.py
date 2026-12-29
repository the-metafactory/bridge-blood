"""Bridge monitoring and restricted receiver entry point."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collector
import feed
import policy
import service
from storage import ROOT, lock, prepare, read, save, transaction


def tick():
    with lock("sample.lock", wait=False):
        service.late_receipt()
        receiver = read("receiver.json", None)
        if receiver:
            if not receiver["enabled"]:
                return
            try:
                current = feed.inbox()
            except (OSError, ValueError, subprocess.SubprocessError):
                cached = read("view.json", {})
                cached["banner"] = "Receiver offline · cached"
                save("view.json", cached)
                raise
            if not receiver["notify"]:
                return
        else:
            with transaction() as state:
                if not state["enabled"] or state["paused"]:
                    return
                cursor, sampled = state["cursor"], state["sampled"]
            if time.time()-sampled >= 55 or time.time() < sampled:
                try:
                    sample, cursor = collector.collect(cursor)
                except (OSError, ValueError, subprocess.SubprocessError):
                    sample = None
                with transaction(int(time.time())) as state:
                    if not state["enabled"] or state["paused"]:
                        return
                    if sample is None:
                        state["failed"] = True
                        state["coverage"] = []
                        for item in state["incidents"].values():
                            if item["open"]:
                                item["known"] = False
                        return
                    policy.reconcile(state, sample, int(time.time()))
                    state["cursor"] = cursor
                    state["coverage"] = [dict(source=s["source"], host=s["host"], coverage=s["coverage"],
                                              count=len(s["rows"]), checked=sum(r["checked"] for r in s["rows"]))
                                         for s in sample["sources"]]
            current = feed.inbox()
        service.present(current, int(time.time()))


def print_inbox(snapshot, brief=False):
    if not snapshot["fresh"]:
        print("Monitor inactive or stale · evidence may be outdated")
    rows = [row for row in snapshot["rows"] if not brief or row["ref"] in snapshot["brief"]]
    if not rows:
        print("No current items in this view.")
    for row in rows:
        print(policy.clean(row["label"],300), "·", policy.clean(row["next"]), "\n ", row["ref"])


def device_key():
    if not (ROOT/"device").exists():
        subprocess.run(["/usr/bin/ssh-keygen","-q","-t","ed25519","-N","","-C","BridgeReceiver",
                        "-f",ROOT/"device"],check=True)
    print((ROOT/"device.pub").read_text().strip())


def show_status(receiver):
    now = int(time.time())
    status = dict(role="receiver" if receiver else "mini", installed=service.PLIST.exists(),
                  presentation=read("presentation.json", {}).get("status","not requested"))
    if receiver:
        status.update(receiver)
    else:
        with transaction() as state:
            status["coverage"] = state.get("coverage",[])
            status.update({k:state[k] for k in ("enabled","paused","sampled","notify","devices")})
    panel = read("view.json", {})
    status.update(lastSync=panel.get("updated",0), banner=panel.get("banner","No sample"),
                  stale=not panel.get("fresh") or not policy.is_fresh(panel.get("updated",0),now))
    print(json.dumps(status, indent=2))


def set_enrollment(name, args, receiver):
    if receiver or not re.fullmatch(feed.DEVICE,args.device):
        raise ValueError("Invalid device")
    with transaction() as state:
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
    if name == "device-key":
        return device_key()
    if name == "status":
        return show_status(receiver)
    if name in ("enroll","revoke"):
        return set_enrollment(name,args,receiver)
    if name == "receive":
        feed.exchange(args.host, dict(action="pull"))
        prior = receiver or {}
        receiver = dict(host=args.host, enabled=True, notify=prior.get("host")==args.host and prior.get("notify",False))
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
            save("view.json", dict(banner="Monitor "+name+"d", rows=[],brief=[],updated=int(time.time())))
    if name in ("enable","receive","disable"):
        service.agent(name != "disable")


def main():
    os.umask(0o077)
    if os.getenv("BRIDGE_DEMO") == "1":
        raise ValueError("Monitoring is unavailable in demos")
    parser = argparse.ArgumentParser(prog="bridge_blood")
    commands = parser.add_subparsers(dest="topic",required=True)
    monitor = commands.add_parser("monitor").add_subparsers(dest="command",required=True)
    for name in ("enable","disable","pause","resume","status","tick","device-key"):
        monitor.add_parser(name)
    monitor.add_parser("preview").add_argument("--once",action="store_true")
    monitor.add_parser("notifications").add_argument("mode",choices=["on","off"])
    monitor.add_parser("receive").add_argument("host")
    for name in ("enroll","revoke","feed"):
        monitor.add_parser(name).add_argument("device")
    inbox = commands.add_parser("inbox")
    inbox.add_argument("action", nargs="?",default="pull",choices=["ack","snooze","archive","pull"])
    inbox.add_argument("ref",nargs="?")
    inbox.add_argument("duration",nargs="?",choices=["1h"])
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
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print("Bridge monitor:", str(error) if isinstance(error,ValueError) else type(error).__name__,
              file=sys.stderr)
        sys.exit(1)
