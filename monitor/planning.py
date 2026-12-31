"""Local assignments and explicitly enabled, read-only project routines."""
import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
from insights import clean
from policy import local
from storage import lock, read, save, transaction
from timeline import commits

FILE = "planning.json"
LOCK = "planning.lock"
TIMEOUT = 120
CODEX = Path.home()/".local/bin/codex"


def load():
    return read(FILE, {"tasks": {}, "routines": {}})


def field(text, limit=256):
    if not text.strip() or clean(text, limit) != text:
        raise ValueError(f"Use a printable line of up to {limit} characters without sensitive data")
    return text


def blockers(task, tasks):
    return [key for key in task["depends"] if tasks[key]["status"] != "done"]


def task_view(task, tasks):
    unmet = blockers(task, tasks)
    return dict(task, status="blocked" if unmet else task["status"], blockedBy=unmet,
                downstream=[key for key,t in tasks.items() if task["id"] in blockers(t,tasks)])


def checkout(project):
    commits(project)
    info = Path(project).stat()
    return [info.st_dev, info.st_ino]


def project_name(value):
    if not os.path.isabs(value):
        return field(value)
    if len(value)>512 or str(Path(value)) != value:
        raise ValueError("Use a canonical project path")
    for part in Path(value).parts:
        field(part)
    return value


def schedule(args, now):
    if not 5 <= args.minutes <= 525600:
        raise ValueError("Use an interval of 5 to 525600 minutes")
    project = project_name(args.project)
    return dict(project=project, checkout=checkout(project), prompt=field(args.prompt,1000),
                interval=args.minutes*60, paused=True, next=None, runs=[], created=now)


def summary(now):
    data = load()
    lines = []
    for record in data["tasks"].values():
        task = task_view(record, data["tasks"])
        detail = task["status"] + (" · "+task["outcome"] if task["outcome"] else "")
        if task["blockedBy"]:
            detail += " by " + ", ".join(task["blockedBy"])
        if task["downstream"]:
            detail += " · blocks " + ", ".join(task["downstream"])
        lines.append(f'{task["id"]} · {task["project"]} · {task["owner"]} · {task["objective"]} · {detail}')
    for key,r in data["routines"].items():
        when = "paused" if r["paused"] else ("due" if now >= r["next"] else
                "next "+local(r["next"]).strftime("%Y-%m-%d %H:%M %Z"))
        last = r["runs"][-1] if r["runs"] else {}
        lines.append(f'{key} · {r["project"]} · {when} · {last.get("status","no runs")} {last.get("result","")}')
    if lines:
        lines.append("Details and history · bridge_blood plan show ID")
    return lines


def require_terminal(action):
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise ValueError(action+" requires an interactive terminal")


def confirm_id(key, action):
    if input("Type the ID to "+action+" > ")!=key:
        raise ValueError("Record unchanged")


def activate(key):
    require_terminal("Resume")
    item = load()["routines"].get(key)
    if not item or not item["paused"]:
        raise ValueError("Choose a paused routine")
    if checkout(item["project"]) != item["checkout"]:
        raise ValueError("Checkout replaced. Create a new routine")
    print("Schedule unattended read-only Codex every",item["interval"]//60,"minutes")
    print("Project",item["project"])
    print("Prompt",item["prompt"])
    print("This can use model credits and send project context to Codex.")
    confirm_id(key,"enable")
    with lock(LOCK):
        data = load()
        if data["routines"].get(key) != item or item.get("active"):
            raise ValueError("Routine changed or still running. Inspect it before resuming")
        item.update(paused=False,next=int(time.time())+item["interval"])
        data["routines"][key] = item
        save(FILE,data)
    print(json.dumps(item))


def build_parser():
    parser = argparse.ArgumentParser(prog="bridge_blood plan",
            description="Record work locally. Create paused schedules with routine PROJECT MINUTES PROMPT.",
            epilog="Run plan resume ID in a terminal to enable a routine on a monitored Mini.")
    commands = parser.add_subparsers(dest="action",required=True)
    cmd = commands.add_parser("add")
    cmd.add_argument("project")
    cmd.add_argument("owner")
    cmd.add_argument("objective")
    cmd.add_argument("--session",default="")
    cmd.add_argument("--depends",nargs="+",default=[])
    cmd = commands.add_parser("handoff")
    cmd.add_argument("id")
    cmd.add_argument("owner")
    cmd.add_argument("--session",default="")
    cmd = commands.add_parser("finish")
    cmd.add_argument("id")
    cmd.add_argument("outcome")
    cmd = commands.add_parser("routine")
    cmd.add_argument("project")
    cmd.add_argument("minutes",type=int)
    cmd.add_argument("prompt")
    for name in ("show","pause","resume","remove"):
        commands.add_parser(name).add_argument("id")
    commands.add_parser("list")
    return parser


def removable(data, key):
    tasks = data["tasks"]
    if key in tasks:
        if tasks[key]["status"]!="done" or any(key in t["depends"] for t in tasks.values()):
            raise ValueError("Choose a completed assignment with no references")
        return "tasks",tasks[key]
    item = data["routines"].get(key)
    if not item:
        raise ValueError("Unknown assignment or routine")
    if not item["paused"] or item.get("active"):
        raise ValueError("Choose a paused, inactive routine")
    return "routines",item


def remove(key):
    require_terminal("Removal")
    group, item = removable(load(),key)
    print("Remove this record and its entire history?",json.dumps(item))
    confirm_id(key,"remove")
    with lock(LOCK):
        data = load()
        if removable(data,key)!=(group,item):
            raise ValueError("Record changed. Inspect it before removing")
        del data[group][key]
        save(FILE,data)
    print(json.dumps(dict(removed=key)))


def add_task(tasks, key, args):
    if len(tasks)>=500 or len(args.depends)>32 or any(d not in tasks for d in args.depends):
        raise ValueError("Use up to 32 existing prerequisites and 500 assignments")
    tasks[key] = dict(id=key,project=project_name(args.project),objective=field(args.objective),
                      depends=list(dict.fromkeys(args.depends)),history=[],status="open",outcome="")
    handoff(tasks[key],args)


def handoff(task, args):
    session = args.session
    if session.startswith("session:"):
        if session!="session:"+str(uuid.UUID(session[8:])):
            raise ValueError("Expected a full Rex session ID")
    elif session:
        session = field(session)
    task.update(owner=field(args.owner,100),session=session)


def finish(task, tasks, outcome):
    if blockers(task,tasks):
        raise ValueError("Resolve dependencies first")
    task.update(status="done",outcome=field(outcome))


def change_task(tasks, key, args, now):
    if args.action=="add":
        add_task(tasks,key,args)
    elif key not in tasks or tasks[key]["status"]=="done":
        raise ValueError("Choose an open assignment")
    elif args.action=="handoff":
        handoff(tasks[key],args)
    else:
        finish(tasks[key],tasks,args.outcome)
    task = tasks[key]
    task["history"].append(dict(at=now,action=args.action,owner=task["owner"],session=task["session"]))
    return task_view(task,tasks)


def dispatch(data, args, now):
    tasks, routines = data["tasks"],data["routines"]
    key = getattr(args,"id",None) or uuid.uuid4().hex[:12]
    if args.action=="list":
        return dict(tasks=[task_view(t,tasks) for t in tasks.values()],routines=list(routines.values()))
    if args.action=="show":
        if key in tasks:
            return task_view(tasks[key],tasks)
        if key in routines:
            return routines[key]
        raise ValueError("Unknown assignment or routine")
    if args.action in ("add","handoff","finish"):
        return change_task(tasks,key,args,now)
    if args.action=="routine":
        if len(routines)>=32:
            raise ValueError("Routine limit reached")
        routines[key] = dict(schedule(args,now),id=key)
    elif args.action=="pause" and key in routines:
        routines[key].update(paused=True,next=None)
    else:
        raise ValueError("Unknown routine")
    return routines[key]


def main(argv):
    args = build_parser().parse_args(argv)
    if args.action=="resume":
        return activate(args.id)
    if args.action=="remove":
        return remove(args.id)
    with lock(LOCK):
        data = load()
        result = dispatch(data,args,int(time.time()))
        if args.action not in ("show","list"):
            save(FILE,data)
    print(json.dumps(result))


def settle(item, now, status, result):
    item.pop("active")
    item["runs"][-1].update(finished=now,status=status,result=result)
    if status!="done":
        item.update(paused=True,next=None)


def tick(now):
    """Reserve at most one run. A lost runner pauses the routine for inspection."""
    with lock(LOCK,wait=False):
        data = load()
        routines = data["routines"]
        for item in routines.values():
            if item.get("active") and now-item["runs"][-1]["started"]>TIMEOUT+60:
                settle(item,now,"interrupted","Verify the previous run before resuming")
                save(FILE,data)
        due = [r for r in routines.values() if not r["paused"] and not r.get("active") and r["next"]<=now]
        if not due:
            return
        item = min(due,key=lambda r:r["next"])
        token = uuid.uuid4().hex
        item.update(active=token,next=now+item["interval"])
        item["runs"] = item["runs"][-19:]+[dict(started=now,status="reserved",id=token)]
        save(FILE,data)
        try:
            subprocess.Popen([sys.executable,"-I",str(Path(__file__).resolve()),item["id"],token],
                             stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                             start_new_session=True)
        except OSError:
            settle(item,now,"failed","Runner unavailable")
            save(FILE,data)


def codex_command(report):
    return [CODEX,"exec","--sandbox","read-only","--ephemeral","--ignore-user-config",
            "--no-subagents","--no-read-memories","--web-search","disabled","-c",'approval_policy="never"',
            "--output-last-message",report,"-"]


def launch(item, report):
    home = str(Path.home())
    env = dict(HOME=home,PATH=home+"/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin")
    return subprocess.Popen(codex_command(report),cwd=item["project"],env=env,stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)


def run(key, token, report):
    with lock("sample.lock"),lock(LOCK):
        data = load()
        item = data["routines"].get(key)
        if not item or item.get("active")!=token or item["runs"][-1]["status"]!="reserved":
            return None
        with transaction(readonly=True) as state:
            enabled = state["enabled"] and not state["paused"] and not read("receiver.json",None)
        if int(time.time())-item["runs"][-1]["started"]>60:
            return "interrupted","Reservation expired before launch"
        if item["paused"] or not enabled:
            return "cancelled","Paused before launch"
        if checkout(item["project"])!=item["checkout"]:
            return "failed","Checkout replaced"
        item["runs"][-1]["status"]="running"
        save(FILE,data)
        proc = launch(item,report)
    return supervise(proc,item["prompt"],report)


def supervise(proc, prompt, report):
    with proc:
        try:
            proc.communicate(prompt.encode(),timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError:
                pass
            return "interrupted","Timed out. Check the previous run before resuming"
        if proc.returncode:
            return "failed",f"Codex exited {proc.returncode}"
    with report.open("rb") as output:
        text = clean(output.read(4096).decode(errors="replace"),500)
    return ("done",text) if text else ("failed","No report")


def worker(key, token):
    try:
        with tempfile.TemporaryDirectory() as folder:
            result = run(key,token,Path(folder)/"report")
    except (ValueError, OSError, subprocess.SubprocessError):
        result = "failed","Review the checkout, monitor and local Codex installation"
    if result:
        with lock(LOCK):
            data = load()
            item = data["routines"].get(key)
            if item and item.get("active")==token:
                settle(item,int(time.time()),*result)
                save(FILE,data)


if __name__=="__main__" and len(sys.argv)==3:
    worker(*sys.argv[1:])
