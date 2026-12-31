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
MARKERS = r"(?i)(?:password|passwd|secret|api[-_ ]?key|access[-_ ]?token|token\s*[:=]|bearer\s|private key|://\S+@|\bsk-[a-z0-9_-]{16,}|gh[pousr]_|github_pat_|AKIA[A-Z0-9])"
SECRET = re.compile(MARKERS + r"|[A-Za-z0-9_+/=-]{36,}")
PATH_SECRET = re.compile(MARKERS + r"|[A-Za-z0-9_+=-]{36,}")


def clean(text, limit=128, pattern=SECRET):
    text = " ".join(str(text).split())
    if pattern.search(text):
        return "[sensitive content hidden]"
    return "".join(c for c in text if not unicodedata.category(c).startswith("C"))[:limit]


def chosen_thread(agent, pid, block, session):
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
    return thread, r.get("trusted") is True


def resume_path(agent, pid, cwd, block, session):
    chosen = chosen_thread(agent, pid, block, session)
    if not chosen:
        return
    thread, trusted = chosen
    inferred = False
    if agent == "codex":
        root = Path.home()/".codex/sessions"
        files = list(root.glob("*/*/*/rollout-*-"+thread+".jsonl"))
        if not trusted:
            opened = subprocess.check_output(["/usr/sbin/lsof", "-nP", "-p", pid, "-Fcn"],
                                             stderr=subprocess.DEVNULL, timeout=.55).splitlines()
            if b"ccodex" not in opened:
                return
            inferred = not any(b"n"+os.fsencode(f) in opened for f in files)
    elif trusted:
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
        chunks = [raw]
        if partial:
            stream.seek(-2500000, 2)
            chunks = [raw[:500000].rpartition(b"\n")[0], stream.read(2500000).partition(b"\n")[2]]
        rows = []
        for i, chunk in enumerate(chunks):
            if i:
                rows.append(None)
            for line in chunk.splitlines(keepends=True):
                try:
                    obj = json.loads(line)
                    if isinstance(obj, dict):
                        rows.append(obj)
                except (ValueError, RecursionError):
                    partial = True
                    # A writer can still be appending this last record. No later
                    # samples exist that could be attributed across the gap.
                    if i+1 < len(chunks) or line.endswith((b"\n", b"\r")):
                        rows.append(None)
        return rows, partial


def parse_claude(p):
    kind = p.get("type")
    if kind not in ("user", "assistant"):
        return "", []
    parts = p["message"].get("content", [])
    if isinstance(parts, str):
        parts = [dict(type="text", text=parts)]
    question, calls = "", []
    for item in parts:
        if item.get("type") == "text" and kind == "user" and not p.get("isMeta"):
            question = item["text"]
        elif item.get("type") in ("tool_use", "tool_result"):
            calls.append(item)
    return question, calls


def parse_codex(p, native):
    kind = p.get("type")
    if kind == "message" and p.get("role") == "user" and not native:
        return " ".join(x.get("text", "") for x in p.get("content", []) if x.get("type") == "input_text"), []
    if kind == "user_message":
        return p.get("message"), []
    if kind == "function_call":
        try:
            args = json.loads(p["arguments"])
        except ValueError:
            args = {}
        return "", [dict(type="tool_use", name=p["name"], id=p.get("call_id"), input=args)]
    if kind == "function_call_output":
        return "", [dict(type="tool_result", tool_use_id=p.get("call_id"), content=p.get("output", ""))]
    return "", []


def apply_call(current, call, tools, result):
    if call["type"] == "tool_use":
        name, args = call["name"], call.get("input") or {}
        tools[call.get("id")] = (name, args)
        current["activity"] = "Tool · "+clean(name)
        if name in ("update_plan", "TodoWrite"):
            items = args.get("plan", args.get("todos", []))
            active = next((t.get("step", t.get("content", "")) for t in items if t.get("status") == "in_progress"), "")
            result["plan"] = "%d/%d %s" % (sum(t.get("status") == "completed" for t in items), len(items), clean(active))
        if name in ("Task", "Agent", "spawn_agent"):
            task = clean(args.get("description") or args.get("task_name") or "delegated task", 52)
            result["agents"] = (result["agents"]+" · "+task).strip(" ·")[-160:]
        return
    name, args = tools.pop(call.get("tool_use_id"), ("", {}))
    output = str(call.get("content", ""))
    failed = call.get("is_error") or re.search(r"(?im)^(?:process exited with code|exit code:?) [1-9]", output)
    if failed:
        current["failures"] += 1
    elif name in ("Edit", "Write", "MultiEdit") and args.get("file_path"):
        current["paths"].add(args["file_path"])
    if name in ("Bash", "exec_command") and re.search(r"\b(?:test|pytest|unittest|cargo test|go test)\b", args.get("command", args.get("cmd", ""))):
        current["tests"].extend(re.findall(r"\b\d+ (?:passed|failed)\b", output)[:4])


def format_receipt(last):
    duration = ""
    try:
        duration = "%ds · " % (parse_date(last["end"])-parse_date(last["at"])).total_seconds()
    except ValueError:
        pass
    tests = ", ".join(last["tests"][-4:]) or "tests unknown"
    return f'{duration}{len(last["paths"])} observed edits · {tests} · {last["failures"]} reported errors'


def display_path(path, cwd):
    if os.path.isabs(path) and os.path.isabs(cwd):
        try:
            path = str(Path(path).relative_to(cwd))
        except ValueError:
            pass
    return clean(path, 240, pattern=PATH_SECRET)


COMMAND_TAGS = ("<command-name>", "<command-message>")
COMMAND_ENDS = ("<local-command-stdout>", "[Request interrupted")
WRAPPERS = ("<environment_context>", "# AGENTS.md", "<system-reminder>", "<permissions instructions>",
            "<skills_instructions>", "<subagent_notification>") + COMMAND_TAGS + COMMAND_ENDS


def pending_command(text, stamp):
    # Extract the slash name alone, never arguments or expanded skill text.
    tag = re.search(r"<command-name>\s*/?([\w:.-]+)\s*</command-name>", text)
    if not tag:
        tag = re.search(r"<command-message>\s*/?([\w:.-]+)\s*</command-message>", text)
    if tag and tag[1] not in ("clear", "model"):
        return "/"+tag[1], stamp
    return None


def rollup(rows, agent, partial=False, cwd=""):
    result = dict(objective="", plan="", agents="", resources="",
                  coverage="Partial transcript" if partial else "Local transcript")
    turns, tools, current = [], {}, None
    pending = None
    native = any(isinstance(r.get("payload"),dict) and r["payload"].get("type") == "user_message" for r in rows if r is not None)
    for row in rows:
        if row is None:
            # No attribution across a sampling gap or unreadable record. Keep
            # observed history but resume only at a new, verified user request.
            current = pending = None
            tools.clear()
            result.update(plan="", agents="", resources="", context_percent=0)
            continue
        stamp = row.get("timestamp", "")
        p = row.get("payload") if agent == "codex" else row
        if not isinstance(p, dict):
            continue
        kind = p.get("type")
        question, calls = parse_claude(p) if agent == "claude" else parse_codex(p, native)
        if agent == "claude":
            if isinstance(question, str) and question.strip():
                text = question.lstrip()
                if text.startswith(COMMAND_TAGS):
                    pending = pending_command(text, stamp)
                elif text.startswith(COMMAND_ENDS):
                    pending = None
            elif kind == "assistant" and pending:
                # Only an assistant response confirms the command started work.
                question, stamp = pending
        if kind == "token_count" and p.get("info"):
            info = p["info"]
            if info.get("model_context_window"):
                result["context_percent"] = int(100*info["last_token_usage"]["total_tokens"]/info["model_context_window"])
                result["resources"] = "Context %d%%" % result["context_percent"]
        if isinstance(question, str) and question.strip() and not question.lstrip().startswith(WRAPPERS):
            pending = None
            request = clean(question)
            result["objective"] = result["objective"] or request
            current = dict(at=stamp, request=request, activity="Requested · "+request, paths=set(),
                           failures=0, tests=[], end="", done=False)
            turns.append(current)
            tools.clear()
        if current is None:
            continue
        if kind == "patch_apply_end" and p.get("success"):
            current["paths"].update(p.get("changes", {}))
        for call in calls:
            apply_call(current, call, tools, result)
        if kind == "task_complete" or (kind == "assistant" and p["message"].get("stop_reason") == "end_turn"):
            current.update(done=True, end=stamp, activity="Turn finished · "+current["request"])
            current = None
        elif kind == "turn_aborted":
            current["activity"] = "Interrupted"
            current = None
    if not turns:
        result["coverage"] += " · no verified user turn"
        return result, []
    t = turns[-1]
    last = next((x for x in reversed(turns) if x["done"]), None)
    result["activity"] = t["activity"]
    result["changes"] = "\n".join(display_path(f, cwd) for f in sorted(t["paths"])[:60])
    if last:
        result["receipt"] = format_receipt(last)
    if not t["done"]:
        result["coverage"] += " · completion unconfirmed"
    return result, turns[-40:]


def parse_date(stamp):
    stamp = re.sub(r"\.(\d+)",lambda m: "."+m[1][:6].ljust(6,"0"),stamp)
    return datetime.fromisoformat(stamp.replace("Z","+00:00")).astimezone()


def timeline_events(turns, group, flags):
    _, pid, cwd, block, session = group
    events = []
    for t in turns:
        if not t["at"]:
            continue
        at = parse_date(t["end"] or t["at"])
        events.append(dict(block=block,pid=pid,session=session,at=at.strftime("%m-%d %H:%M"),
                           project=clean(Path(cwd).name),activity=t["activity"],epoch=at.timestamp(),
                           flags=" ".join(flags)))
    return events


def inspect(group):
    agent, _, cwd, _, _ = group
    try:
        found = resume_path(*group)
        if not found:
            raise ValueError()
        path, inferred, thread = found
        rows, partial = records(path)
        if inferred:
            meta = rows[0]["payload"] if rows and rows[0] else {}
            if meta.get("id") != thread or meta.get("cwd") != cwd or not os.path.isabs(cwd):
                raise ValueError()
        result, turns = rollup(rows, agent, partial, cwd)
        import recovery
        result["resources"] = recovery.resources(rows,result)
        flags = []
        if inferred:
            flags.append("inferred")
            result["coverage"] += " · inferred link"
        if partial:
            flags.append("partial")
        if time.time()-path.stat().st_mtime > 3600:
            flags.append("stale")
            result["coverage"] += " · stale"
        return result, timeline_events(turns, group, flags)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, subprocess.SubprocessError):
        pass
    return dict(unavailable=True,coverage="Transcript unavailable"), []


def stream_events(proc):
    """Return True on parent shutdown, False when the stream needs to reconnect."""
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
                    return True
                chunk = os.read(proc.stdout.fileno(),65536)
                if not chunk:
                    return False
                data = tail+chunk
                pending |= bool(re.search(rb'program_status_(changed|removed)|child_exited|block_closed|session_(created|removed)',data))
                tail = data[-32:]
            if pending and time.monotonic()-last > 1:
                save("change.json",time.time_ns())
                pending, last = False, time.monotonic()


def watch():
    prepare()
    while True:
        with subprocess.Popen(REX+["events","--all","--json"],env=ENV,stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as proc:
            try:
                if stream_events(proc):
                    return
            finally:
                proc.kill()
        with selectors.DefaultSelector() as sel:
            sel.register(sys.stdin,selectors.EVENT_READ)
            if sel.select(8):
                return


PANE_FIELDS = 5
ACTIVITY_PANES = 50


def main(args):
    if args == ["watch"]:
        watch()
    elif args[0] == "diff" and len(args)==1+PANE_FIELDS:
        import changes
        try:
            text = changes.diff(args[1:])
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
            text = "Diff unavailable · check the active pane and checkout"
        print(json.dumps(dict(text=text)))
    elif args[0] == "session" and len(args) == 1+PANE_FIELDS:
        print(json.dumps(inspect(args[1:])[0]))
    elif args[0] == "timeline" and len(args)%PANE_FIELDS == 1:
        stop = min(len(args), 1+ACTIVITY_PANES*PANE_FIELDS)
        groups = [args[i:i+PANE_FIELDS] for i in range(1,stop,PANE_FIELDS)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            snapshots = list(pool.map(inspect, groups))
        unavailable = sum(bool(result.get("unavailable")) for result, _ in snapshots)
        events = [event for _, rows in snapshots for event in rows]
        events.sort(key=lambda e:e["epoch"], reverse=True)
        print(json.dumps(dict(events=events[:150], unavailable=unavailable)))
