"""End-to-end operator approval against isolated fixtures. No live Rex, agent, or model."""
import datetime
from pty_harness import REDRAW, open_terminal, read_frame, write_inbox_view
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
CODEX = runpy.run_path(str(ROOT/"scripts/check-delivery-codex.py"))
READING = '''
    let host = "11111111-1111-4111-8111-111111111111"
    let pane = Pane {server:host.clone(), session:"session:$host",window:"window:$host",block:"block:$host"}
    let record = Obs {source:"rex", title:"Synthetic", id:"fixture", state:.Decision, host:"Fixture",
        agent:"Codex", monitor_status:"done", session_id:pane.session.clone(), foreground_name:"codex", foreground_pid:11, pending_questions:true, pane,
        updated_at:"STAMP"}
    let data: Vec<Reading> = [Reading {source:"rex",host:"Fixture",coverage:.Ready,items:[record]}]
'''

FIXTURE = r'''
import json, os, sys, time
from pathlib import Path
mode = Path("mode").read_text()
host = "11111111-1111-4111-8111-111111111111"
sid,wid,bid = "session:"+host, "window:"+host, "block:"+host
'''
REX = r'''
a = sys.argv[4:]
if a == ["whoami","--json"]:
    out = dict(host_id=host,endpoint="unix:///fixture")
elif a == ["block","inspect","-s",sid,"-w",wid,bid,"--json"]:
    out = dict(session_id=sid,block=dict(host_id=host,block_id=bid,window_id=wid,
        placement="placed",creator_name="com.superlogical.terminal"))
elif a == ["block","call","-s",sid,"-b",bid,"process","{}"]:
    out = dict(foreground=dict(name="codex",pid=11))
elif a == ["block","call","-s",sid,"-b",bid,"program_resume_records","{}"]:
    out = dict(records=[dict(chosen=True,trusted=mode!="untrusted",program="codex",
        owner=dict(name="codex",pid=12 if mode=="pid" else 11),
        command=["codex","resume",host if mode=="redirect" else thread])])
elif a[:4] == ["do","-s",sid,"-e"] and 'read("format"' in a[4]:
    text = "Q1: Continue?\n›" if mode!="changed" else "Q1: Changed?\n›"
    out = dict(session=sid,block=bid,pid=11,text=text,at=stamp if any(x.startswith("at=") for x in a) else "")
else:
    Path("unexpected").touch()
    raise SystemExit(1)
print(json.dumps(out))
'''
SERVER = r'''
assert sys.argv[1:] == ["app-server","--stdio"]
assert os.environ["CODEX_HOME"] == str(Path.cwd()/".codex")
assert "SECRET" not in os.environ
queue = [{}] if mode=="pending" else []
if mode=="slow":
    time.sleep(.5)
turn_reads = 0
seen = set()
for raw in sys.stdin:
    req = json.loads(raw)
    if "id" in req:
        assert req["id"] not in seen
        seen.add(req["id"])
    method = req["method"]
    p = req["params"]
    if method.startswith("thread/"):
        assert p["threadId"] == thread
    if method == "initialize":
        result = {}
    elif method == "initialized":
        continue
    elif method == "thread/read":
        result = dict(thread=dict(id=thread,source="cli",status=dict(type="notLoaded")))
    elif method == "thread/turns/list":
        if p["limit"] == 8:
            sent = json.loads(Path("attempts").read_text().splitlines()[0])
            client = sent["clientUserMessageId"] if mode != "unrelated" else host
            item = dict(type="userMessage",clientId=client)
            status = "inProgress" if mode == "active-reply" else "completed"
            result = dict(data=[dict(id=host,status=status,items=[item])])
            print(json.dumps(dict(id=req["id"],result=result)),flush=True)
            continue
        turn_reads += 1
        assert p["limit"] == 1 and p["itemsView"] == "full"
        result = dict(data=[dict(id=host if mode=="turn" or (mode=="race" and turn_reads==2) else turn,
            status="inProgress" if mode=="active" else "completed",error=None,itemsView="full",
            completedAt=epoch-(60 if mode=="old" else 0),items=[dict(type="agentMessage",
                phase="final_answer",text="Q1: Other?" if mode=="question" else "Q1: Continue?")])])
    elif method == "thread/queue/list":
        more = mode=="paged" or (mode=="paged-receipt" and queue)
        result = dict(data=queue,nextCursor="later" if more else None)
    elif method == "thread/queue/add":
        with Path("attempts").open("a") as log:
            print(json.dumps(p),file=log)
        if mode=="dropped":
            break
        assert not queue
        queue = [dict(id=host,clientUserMessageId=p["clientUserMessageId"],input=p["input"])]
        result = dict(queuedSubmission=queue[0])
    else:
        Path("unexpected").touch()
        raise SystemExit(1)
    print(json.dumps(dict(id=req["id"],result=result)),flush=True)
    if method=="thread/queue/add" and mode=="mismatch":
        queue[0]["input"][0]["text"] = "different"
'''


def prepare(root, real, reading=READING, rex=REX, server=SERVER):
    home = root/".codex"
    thread, turn = CODEX["seed"](home, "fixture" if real else "openai")
    stamp = json.loads(next(home.rglob("*.jsonl")).read_text().splitlines()[0])["timestamp"]
    epoch = int(datetime.datetime.fromisoformat(stamp.replace("Z","+00:00")).timestamp())
    for src in ROOT.glob("*.blood"):
        shutil.copyfile(src,root/src.name)
    app = root/"inbox_open.blood"
    line = "    live(read_pair(),label)"
    assert line in app.read_text()
    app.write_text(app.read_text().replace(line, reading.replace("STAMP",stamp)+"    move data"))
    app = root/"terminal.blood"
    line = "    let data = if w.demo { demo(w.online) } else { live(pair) }"
    source = app.read_text()
    assert source.count(line) == 1
    app.write_text(source.replace(line, reading.replace("STAMP",stamp)))
    subprocess.run(["blood","build","-o",root/"bridge_blood"],cwd=root,check=True,timeout=120)
    codex = root/".local/bin/codex"
    codex.parent.mkdir(parents=True)
    for path, script in [(root/"rex",rex),(codex,server)]:
        if path == codex and real:
            path.symlink_to(Path(shutil.which("codex")).resolve())
            (codex.parent/"node").symlink_to(Path(shutil.which("node")).resolve())
            continue
        path.write_text(f"#!{sys.executable}\nthread={thread!r}\nturn={turn!r}\nstamp={stamp!r}\nepoch={epoch}\n"
                        +FIXTURE+script)
        path.chmod(0o700)
    return thread, turn


def check_consumption(root, env, thread, request, real):
    setting = root/"mode"

    def observe():
        out = subprocess.check_output([root/"bridge_blood","followups","--id",request,"--json"],
                                      cwd=root,env=env,text=True,timeout=15)
        assert "fixture-answer" not in out
        item, = json.loads(out)["items"]
        assert item["target"]==thread and item["id"]==request
        return item
    if real:
        assert observe()["evidence"] == "checked" and observe()["status"] == "queued"
        CODEX["exercise"](root/".codex", thread, False, consume=True)
        assert observe()["status"] == "consumed · turn completed"
        assert observe()["evidence"] == "recorded"
    else:
        setting.write_text("unrelated")
        assert observe()["evidence"] == "unknown"
        setting.write_text("active-reply")
        assert observe()["status"] == "consumed · work resumed"
        setting.write_text("completed-reply")
        assert observe()["status"] == "consumed · turn completed"
        assert observe()["evidence"] == "recorded"


def open_question_alert(root,env,frame):
    stamp = json.loads(next((root/".codex").rglob("*.jsonl")).read_text().splitlines()[0])["timestamp"]
    at = int(datetime.datetime.fromisoformat(stamp.replace("Z","+00:00")).timestamp()*1000)
    link = dict(page="task", id="fixture", source="rex", pid=11, at=at-1000, status="done",
                session="session:11111111-1111-4111-8111-111111111111",question=True)
    file, view = write_inbox_view(env,"Synthetic alert",link,urgent=True)
    frame("i","Enter open")
    frame("Q","Task changed")
    link["at"] = at
    file.write_text(json.dumps(view))
    frame("\r","DETAIL")
    frame("b","Synthetic alert")
    frame("Q","ANSWER QUESTIONS")
    assert json.loads(file.read_text()) == view


def early_approval(master, setting, attempts, frame):
    # Keys pressed while Bridge prepares the approval screen must not approve it.
    setting.write_text("slow")
    os.write(master,b"s")
    time.sleep(.1)
    os.write(master,b"y")
    frame("","QUEUE IN LOCAL CODEX?")
    frame("b","UNSENT REPLY")
    assert not attempts.read_text()
    setting.write_text("")


def exercise(root, thread, turn, mode, real):
    env = dict(PATH=str(root), HOME=str(root), CODEX_HOME=str(root/".codex"),
               XDG_STATE_HOME=str(root/("state-"+mode)), NO_COLOR="1", SECRET="private", BRIDGE_DEMO="0")
    setting = root/"mode"
    setting.write_text("")
    attempts = root/"attempts"
    attempts.write_text("")
    master, slave = open_terminal(28, 80)
    launch = ["remote-start","11111111-1111-4111-8111-111111111111"] if mode=="mismatch" else ["start"]
    proc = subprocess.Popen([root/"bridge_blood",*launch],env=env,cwd=root,stdin=slave,stdout=slave,stderr=slave)

    def frame(key="", expected="", end=REDRAW):
        return read_frame(master, expected, key, end)

    def open_answer():
        frame("\r","Q1: Continue?")
        frame("a","ANSWER QUESTIONS")
        frame("\r","ANSWER 1/1")

    answer = 'Hold "fixture-answer" \\ test 語'
    reviewed = "Q1: "+answer

    def check_restart_guard():
        nonlocal proc
        # New Bridge process and an empty queue cannot authorize a second send.
        setting.write_text("")
        frame("\x03",end=b"\x1b[?1049l")
        assert proc.wait(timeout=3) == 0
        proc = subprocess.Popen([root/"bridge_blood","start"],env=env,cwd=root,stdin=slave,stdout=slave,stderr=slave)
        frame("", "Synthetic")
        open_answer()
        frame(answer+"\r","UNSENT REPLY")
        frame("s","QUEUE IN LOCAL CODEX?")
        frame("y","Already attempted")
        assert len(attempts.read_text().splitlines())==1

    try:
        first = frame("", "Synthetic")
        if mode=="mismatch": assert "REMOTE" in first
        if not mode:
            open_question_alert(root,env,frame)
            frame("\r","ANSWER 1/1")
        else:
            open_answer()
        frame(answer+"\rsy","UNSENT REPLY")
        approval = frame("sy","QUEUE IN LOCAL CODEX?")
        assert thread in approval and turn in approval and reviewed in approval
        assert not attempts.read_text()
        if not real and not mode:
            inbox = Path(env["XDG_STATE_HOME"])/"bridge-blood/monitor/view.json"
            original = inbox.read_text()
            inbox.write_text("{}")
            frame("y","Alert changed")
            assert not attempts.read_text()
            inbox.write_text(original)
            early_approval(master,setting,attempts,frame)
            for bad in ["untrusted","pid","changed","active","old","question","pending","paged"]:
                setting.write_text(bad)
                frame("s","unsent")
            for bad in ["redirect","turn","race","pending"]:
                setting.write_text("")
                frame("s","QUEUE IN LOCAL CODEX?")
                setting.write_text(bad)
                frame("y","unsent")
            setting.write_text("")
            frame("s","QUEUE IN LOCAL CODEX?")
            assert not attempts.read_text()
        setting.write_text(mode)
        frame("yy","QUEUE IN LOCAL CODEX?")
        assert not attempts.read_text()
        frame("y","Queue uncertain" if mode else "Reply queued")
        assert "ANSWER QUESTIONS" not in frame("a")
        if real:
            queue = CODEX["exercise"](root/".codex",thread,False)["data"]
        else:
            queue = [json.loads(s) for s in attempts.read_text().splitlines()]
        assert len(queue)==1
        assert queue[0]["input"] == [dict(type="text",text=reviewed,text_elements=[])]
        assert uuid.UUID(queue[0]["clientUserMessageId"])
        request = queue[0]["clientUserMessageId"]
        state = Path(env["XDG_STATE_HOME"])/"bridge-blood/followups"
        saved, = state.glob("*.json")
        assert saved.stat().st_mode & 0o777 == 0o600
        assert "fixture-answer" not in saved.read_text()
        if not mode:
            check_consumption(root, env, thread, request, real)
            if not real:
                check_restart_guard()
        assert not (root/"unexpected").exists()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        os.close(master)
        os.close(slave)


if __name__ == "__main__":
    real = "--real-codex" in sys.argv
    with tempfile.TemporaryDirectory(prefix="bridge-delivery-") as tmp:
        root = Path(tmp).resolve()
        thread, turn = prepare(root, real)
        if real:
            with CODEX["local_responder"](root/".codex") as responder:
                exercise(root,thread,turn,"",True)
                assert responder.posts == 1
        else:
            for mode in ["","dropped","mismatch","paged-receipt"]:
                exercise(root,thread,turn,mode,False)
        print("PASS · approved queue, verified readback and replay guard")
