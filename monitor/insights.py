"""Read only the current local pane's transcript. No prompts stored by Bridge."""
import concurrent.futures
from datetime import datetime
import json
import os
from pathlib import Path
import re
import selectors
import stat
import subprocess
import sys
import time
import unicodedata
import uuid

from storage import save, prepare

REX = ["rex", "--autostart=false", "--timeout", "1s"]
ENV = {k: v for k, v in os.environ.items() if k != "REX_SERVER"}
SECRET = re.compile(r"(?i)(?:password|passwd|secret|api[-_ ]?key|access[-_ ]?token|token\s*[:=]|bearer\s|private key|://\S+@|sk-\w|gh[pousr]_|github_pat_|AKIA[A-Z0-9]|[A-Za-z0-9_+/=-]{36,})")


def clean(text, limit=128):
    text = " ".join(str(text).split())
    if SECRET.search(text):
        return "[sensitive content hidden]"
    return "".join(c for c in text if not unicodedata.category(c).startswith("C"))[:limit]


def resume_path(agent, pid, cwd, block, session):
    if agent not in ("codex", "claude") or not pid.isdigit() or not int(pid):
        return
    for value, prefix in ((block, "block:"), (session, "session:")):
        if not value.startswith(prefix) or prefix + str(uuid.UUID(value[len(prefix):])) != value:
            return
    data = subprocess.check_output(REX + ["block","call","-s",session,"-b",block,"program_resume_records"],
                                   env=ENV, stderr=subprocess.DEVNULL, timeout=.65)
    rows = [r for r in json.loads(data)["records"] if r.get("chosen")]
    if len(rows) != 1:
        return
    r = rows[0]
    owner, cmd = r["owner"], r["command"]
    if owner["name"] != agent or owner["pid"] != int(pid) or r["program"] != agent or len(cmd) != 3:
        return
    thread = str(uuid.UUID(cmd[2]))
    if thread != cmd[2] or cmd[1] != ("resume" if agent == "codex" else "--resume"):
        return
    inferred = False
    if agent == "codex":
        root = Path.home()/".codex/sessions"
        files = list(root.glob("*/*/*/rollout-*-"+thread+".jsonl"))
        if not r.get("trusted"):
            opened = subprocess.check_output(["/usr/sbin/lsof", "-nP", "-p", pid, "-Fcn"],
                                             stderr=subprocess.DEVNULL, timeout=.55).splitlines()
            if b"ccodex" not in opened:
                return
            inferred = not any(b"n"+os.fsencode(f) in opened for f in files)
    elif r.get("trusted"):
        root = Path.home()/".claude/projects"
        files = list(root.glob("*/"+thread+".jsonl"))
    else:
        return
    if len(files) == 1 and files[0].resolve() == files[0]:
        return files[0], inferred, thread


def records(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid():
            raise ValueError()
        partial = st.st_size > 3000000
        raw = stream.read(3000000)
        if partial:
            stream.seek(-2500000, 2)
            raw = raw[:500000].rpartition(b"\n")[0]+b"\n"+stream.read().partition(b"\n")[2]
        rows = []
        for line in raw.splitlines():
            try:
                obj = json.loads(line)
                if isinstance(obj, dict):
                    rows.append(obj)
            except (ValueError, RecursionError):
                partial = True
        return rows, partial


def rollup(rows, agent, partial=False):
    objective = plan = agents = resources = ""
    turns = []
    tools = {}
    current = None
    native = any(isinstance(r.get("payload"),dict) and r["payload"].get("type") == "user_message" for r in rows)
    for row in rows:
        stamp = row.get("timestamp", "")
        p = row.get("payload") if agent == "codex" else row
        if not isinstance(p, dict):
            continue
        kind = p.get("type")
        content = p.get("message", {})
        question = ""
        calls = []
        if agent == "claude":
            if kind not in ("user","assistant"):
                continue
            parts = content.get("content", [])
            if isinstance(parts,str):
                parts = [dict(type="text",text=parts)]
            for item in parts:
                if item.get("type") == "text" and kind == "user" and not p.get("isMeta"):
                    question = item["text"]
                elif item.get("type") in ("tool_use","tool_result"):
                    calls.append(item)
        elif kind == "message" and p.get("role") == "user" and not native:
            question = " ".join(x.get("text","") for x in p.get("content",[]) if x.get("type") == "input_text")
        elif kind == "user_message":
            question = content
        elif kind == "function_call":
            try:
                args = json.loads(p["arguments"])
            except ValueError:
                args = {}
            calls.append(dict(type="tool_use",name=p["name"],id=p.get("call_id"),input=args))
        elif kind == "function_call_output":
            calls.append(dict(type="tool_result",tool_use_id=p.get("call_id"),content=p.get("output","")))
        elif kind == "token_count" and p.get("info"):
            info = p["info"]
            if info.get("model_context_window"):
                resources = "Context %d%%" % (100*info["last_token_usage"]["total_tokens"]/info["model_context_window"])
        if question and isinstance(question,str) and not question.startswith(("<environment_context>", "# AGENTS.md", "<system-reminder>", "<permissions instructions>", "<skills_instructions>", "<subagent_notification>")):
            objective = objective or clean(question)
            current = dict(at=stamp, activity="Requested · "+clean(question), paths=set(), failures=0,
                           tests=[], end="", done=False)
            turns.append(current)
        if current is None:
            continue
        if kind == "task_complete" or (kind == "assistant" and content.get("stop_reason") == "end_turn"):
            current.update(done=True, end=stamp, activity="Turn finished · "+clean(question or current["activity"].split(" · ")[-1]))
        if kind == "turn_aborted":
            current["activity"] = "Interrupted"
        if kind == "patch_apply_end" and p.get("success"):
            current["paths"].update(p.get("changes",{}))
        for call in calls:
            if call["type"] == "tool_use":
                name, args = call["name"], call.get("input") or {}
                tools[call.get("id")] = (name,args)
                current["activity"] = "Tool · "+clean(name)
                if name in ("update_plan","TodoWrite"):
                    items = args.get("plan", args.get("todos",[]))
                    active = next((t.get("step",t.get("content","")) for t in items if t.get("status") == "in_progress"), "")
                    plan = "%d/%d %s" % (sum(t.get("status") == "completed" for t in items),len(items),clean(active))
                if name in ("Task","Agent","spawn_agent"):
                    agents = (agents+" · "+clean(args.get("description") or args.get("task_name") or "delegated task",52)).strip(" ·")[-160:]
                continue
            name, args = tools.pop(call.get("tool_use_id"), ("",{}))
            output = str(call.get("content",""))
            failed = call.get("is_error") or re.search(r"(?im)^(?:process exited with code|exit code:?) [1-9]",output)
            if failed:
                current["failures"] += 1
            elif name in ("Edit","Write","MultiEdit") and args.get("file_path"):
                current["paths"].add(args["file_path"])
            if name in ("Bash","exec_command") and re.search(r"\b(?:test|pytest|unittest|cargo test|go test)\b",args.get("command",args.get("cmd",""))):
                current["tests"].extend(re.findall(r"\b\d+ (?:passed|failed)\b",output)[:4])
    result = dict(objective=objective, plan=plan, agents=agents, resources=resources,
                  coverage="Partial transcript" if partial else "Local transcript")
    if not turns:
        return dict(coverage="No verified user turn"), []
    t = turns[-1]
    last = next((x for x in reversed(turns) if x["done"]), None)
    result["activity"] = t["activity"]
    result["changes"] = "\n".join(clean(f,240) for f in sorted(t["paths"])[:60])
    if last:
        duration = ""
        try:
            duration = "%ds · " % (parse_date(last["end"])-parse_date(last["at"])).total_seconds()
        except ValueError:
            pass
        tests = ", ".join(last["tests"][-4:]) or "tests unknown"
        result["receipt"] = f'{duration}{len(last["paths"])} observed edits · {tests} · {last["failures"]} reported errors'
    if not t["done"]:
        result["coverage"] += " · completion unconfirmed"
    return result, turns[-40:]


def parse_date(stamp):
    stamp = re.sub(r"\.(\d+)",lambda m: "."+m[1][:6].ljust(6,"0"),stamp)
    return datetime.fromisoformat(stamp.replace("Z","+00:00")).astimezone()


def inspect(group):
    agent, pid, cwd, block, session = group
    try:
        path = resume_path(*group)
        if path:
            path, inferred, thread = path
            rows, partial = records(path)
            if inferred:
                meta = rows[0]["payload"] if rows else {}
                if meta.get("id") != thread or meta.get("cwd") != cwd or not os.path.isabs(cwd):
                    raise ValueError()
            result, turns = rollup(rows, agent, partial)
            import recovery
            result["resources"] = recovery.resources(rows,result)
            if inferred:
                result["coverage"] += " · inferred link"
            if time.time()-path.stat().st_mtime > 3600:
                result["coverage"] += " · stale"
            events = []
            for t in turns:
                if not t["at"]:
                    continue
                at = parse_date(t["end"] or t["at"])
                events.append(dict(block=block,pid=pid,session=session,at=at.strftime("%m-%d %H:%M"),
                                   project=clean(Path(cwd).name),activity=t["activity"],epoch=at.timestamp()))
            return result, events
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, subprocess.SubprocessError):
        pass
    return dict(coverage="Transcript unavailable"), []


def watch():
    prepare()
    while True:
        with subprocess.Popen(REX+["events","--all","--json"],env=ENV,stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as proc:
            try:
                with selectors.DefaultSelector() as sel:
                    sel.register(sys.stdin, selectors.EVENT_READ)
                    sel.register(proc.stdout, selectors.EVENT_READ)
                    save("change.json", time.time_ns())
                    pending = False
                    last = 0
                    tail = b""
                    while True:
                        for key, _ in sel.select(.4):
                            if key.fileobj == sys.stdin:
                                return
                            chunk = os.read(proc.stdout.fileno(),65536)
                            if not chunk:
                                raise EOFError
                            data = tail+chunk
                            pending |= bool(re.search(rb'program_status_(changed|removed)|child_exited|block_closed|session_(created|removed)',data))
                            tail = data[-32:]
                        if pending and time.monotonic()-last > 1:
                            save("change.json",time.time_ns())
                            pending, last = False, time.monotonic()
            except EOFError:
                pass
            finally:
                proc.kill()
        with selectors.DefaultSelector() as sel:
            sel.register(sys.stdin,selectors.EVENT_READ)
            if sel.select(8):
                return


def main(args):
    if args == ["watch"]:
        watch()
    elif args[0] == "diff" and len(args)==6:
        import changes
        try:
            text = changes.diff(args[1:])
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            text = "Diff unavailable · check the active pane and checkout"
        print(json.dumps(dict(text=text)))
    elif args[0] == "session" and len(args) == 6:
        print(json.dumps(inspect(args[1:])[0]))
    elif args[0] == "timeline" and len(args)%5 == 1:
        groups = [args[i:i+5] for i in range(1,min(len(args),251),5)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            events = [e for _, rows in pool.map(inspect,groups) for e in rows]
        events.sort(key=lambda e:e["epoch"], reverse=True)
        print(json.dumps(events[:150]))
