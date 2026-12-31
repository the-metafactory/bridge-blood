"""Exercise the production keyboard and paired socket with isolated Ranger fixtures."""
from pty_harness import write_inbox_view
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import socket
import struct
import subprocess
import sys
import tempfile
import termios
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = r'''
import datetime, json, sys
from pathlib import Path
repo, node, root = "acme/tool", "9", 1
key = repo+"#1"
def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z")
def flag(name):
    return Path(name).exists()
stamp = "2026-01-01T00:00:00Z"
parked = flag("parked")
running = not parked or flag("started")
stopped = flag("stopped")
generation = 8 if flag("new") or flag("started") else 7
pid = None if stopped or not running else 123
status = "stop-requested" if stopped else "running" if running else "parked"
base = dict(repo=repo,root=root,nodeId=node,status=status)
gate = flag("drained")
if Path(sys.argv[0]).name == "dashboard":
    current = [dict(**base,pid=pid,startedAt=stamp,title="Test",stale=False)] if running and not stopped else []
    if flag("other"): current.append(dict(current[0],nodeId="10"))
    reason = dict(detail="Timed out\x1b[2J",**{"class":"transient"})
    notice = dict(**base,key=key,endedAt=stamp,stale=False,title="Test",reason=reason,queued=None,
                  actions=dict(resume=True),operatorHold=flag("hold"))
    entries = [dict(key=key,repo=repo,nodeId=node,root=root,queuedAt=stamp)] if flag("queued") else []
    print(json.dumps(dict(current=current,needsYou=[] if running else [notice],
          maps=[dict(key=key,lane="headless",ok=True,walk="full",servedOnly=False)],
          refreshError=None,refreshing=False,generatedAt=now(),awaitingMerge=[],
          gates=dict(paused=False,drainedMaps=[key] if gate else []),
          resumeQueue=dict(headless=dict(entries=entries))))+"200",end="")
    sys.exit()
args = sys.argv[1:]
assert args[-2:] == ["--config",str(Path.cwd()/".config/ranger/ranger.yaml")]
args = args[:-2]
if args[0] == "journal":
    assert args == ["journal","--repo",repo,"--node",node]
    worker = dict(**base,generation=generation,pid=pid,workerPgid=None,lane="implement",
                  startedAt=stamp,finishedAt=stamp,phase="work",outcome="Timed out")
    if flag("journal-clear"): worker["operatorHold"] = False
    if flag("journal-hold"): worker["operatorHold"] = True
    print(json.dumps(dict(workers=[worker],escalations=[],paused=False)))
    sys.exit()
with open("calls","a") as f:
    f.write(args[0]+"\n")
if args[0] == "drain":
    assert args == ["drain","--map",key]+(["--off"] if gate else [])
    if gate: Path("drained").unlink()
    else: Path("drained").touch()
    print(json.dumps(dict(scope="map",key=key,was=gate,drained=not gate)))
elif args[0] == "stop-node":
    assert args == ["stop-node",node,"--map",key,"--generation","7"]
    if not flag("missing"): Path("stopped").touch()
    if flag("save-failure"): Path(".local/state/bridge-blood/actions.json").chmod(0o644)
    print(json.dumps(dict(ok=True,state="stopped",nodeId=node,map=key,generation=7,recordedGeneration=7)))
else:
    assert args == ["resume-node",node,"--map",key,"--when-free"]
    if flag("queue"):
        Path("queued").touch()
        print(json.dumps(dict(**base,queued=True,lane="headless",queuedAt=stamp)))
    else:
        Path("started").touch()
        print(json.dumps(dict(**base,kind="started",was=status,pid=123)))
'''

def exercise(home):
    for source in ROOT.glob("*.blood"):
        text = source.read_text()
        if source.name == "sources.blood":
            assert '"/usr/bin/curl"' in text
            text = text.replace('"/usr/bin/curl"',json.dumps(str(home/"dashboard")))
        if source.name == "inbox_open.blood":
            text = text.replace("    live(read_pair(),label)",'    [ranger_snapshot("Fixture",ranger_document(),now_ms())]')
        if source.name == "terminal.blood":
            assert "else { live(pair) }" in text
            text = text.replace("else { live(pair) }",'else { let d:Vec<Reading> = [ranger_snapshot("Fixture",ranger_document(),now_ms())]; d }')
        (home/source.name).write_text(text)
    exe = home/"probe"
    subprocess.run(["blood","build","-o",exe],cwd=home,check=True)
    config = home/".config/ranger/ranger.yaml"
    config.parent.mkdir(parents=True)
    config.write_text("fixture")
    for path in [home/"dashboard",home/".local/bin/ranger"]:
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text("#!"+sys.executable+"\n"+FIXTURE)
        path.chmod(0o700)
    server = str(uuid.uuid4())
    remote = "--remote" in sys.argv
    if remote:
        rex = home/"rex"
        rex.write_text("#!"+sys.executable+"\nimport json, sys\nassert sys.argv[-2:]==['whoami','--json']\nprint(json.dumps(dict(host_id="+repr(server)+")))\n")
        rex.chmod(0o700)
    env = dict(HOME=str(home),PATH=str(home)+":"+os.environ["PATH"],BRIDGE_INSTANCE=str(uuid.uuid4()),NO_COLOR="1")
    master,slave = pty.openpty()
    fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack("HHHH",20,47,0,0))
    p = subprocess.Popen([exe,*(["remote-start",server] if remote else [])],env=env,cwd=home,stdin=slave,stdout=slave,stderr=slave)
    os.close(slave)

    def frame(keys="",want=""):
        if keys: os.write(master, keys.encode())
        buf = b""
        end = time.monotonic()+12
        while b"\x1b[J" not in buf:
            assert select.select([master],[],[],max(0,end-time.monotonic()))[0], (keys,p.poll(),buf)
            buf += os.read(master,65536)
        text = buf.decode()
        assert want in text,(want,text)
        return text

    def cli(*args):
        res = subprocess.run([exe,*args],cwd=home,env=env,capture_output=True,timeout=12)
        data = json.loads(res.stdout)
        assert data["ok"] == (res.returncode == 0), data
        return data
    def raw(*args):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(5)
            sock.connect("/tmp/bridge-blood-"+env["BRIDGE_INSTANCE"]+"/live.sock")
            sock.sendall(json.dumps(args).encode()+b"\n")
            with sock.makefile("rb") as response:
                return json.loads(response.readline())
    def worker_proposal(action):
        key = cli("selected")["targetKey"]
        result = cli("request-"+action,key)
        assert result == dict(ok=True,sent=False,map="acme/tool#1",state="awaiting-operator",
                              nodeId="9",generation=7,action=action), result
        view = frame(want="Ivy proposal")
        assert "generation 7" in view and "acme/tool#1" in view,view
        assert not cli("request-"+action,key)["ok"]
        assert not raw("confirm",action)["ok"]
        return view
    def confirm(word,want):
        for letter in word: frame(letter)
        return frame("\r",want)
    try:
        first = frame()
        if remote: assert "REMOTE" in first
        target = cli("selected")["targetKey"]
        if remote:
            assert cli("request-pause",target)["ok"]
            frame(want="Ivy proposal")
            valid = rex.read_text()
            rex.write_text(valid.replace(server,str(uuid.uuid4())))
            confirm("drain","nothing sent")
            assert not (home/"calls").exists()
            rex.write_text(valid)
            frame("b")
            frame("r")
        assert not cli("request-pause","wrong")["ok"]
        proposal = cli("request-pause",target)
        assert proposal == dict(ok=True,sent=False,map="acme/tool#1",state="awaiting-operator"), proposal
        frame(want="Ivy proposal")
        assert not cli("request-pause",target)["ok"]
        frame("drain\r")
        assert not (home/"calls").exists()
        frame("\x1b")
        for command in ("request-stop","request-resume"):
            assert not cli(command,"wrong")["ok"]
            assert not raw(command,target,"confirm")["ok"]
            dry = subprocess.run([exe,command,target],env={**env,"BRIDGE_DEMO":"1"},
                                 cwd=home,capture_output=True,timeout=5)
            assert dry.returncode == 2 and b"live only" in dry.stderr
        assert not cli("request-resume",target)["ok"]
        (home/"other").touch()
        frame("r")
        frame("p")
        frame("j")
        if cli("selected")["highlightedKey"] == target: frame("k")
        assert cli("selected")["targetHint"]["disruptive"] == "clarify"
        for command in ("request-stop","request-resume"):
            assert "Pin and highlight" in cli(command,target)["error"]
        frame("p")
        (home/"other").unlink()
        frame("r")
        frame("j")
        worker_proposal("stop")
        frame("\x1b")
        assert not (home/"calls").exists()
        frame("\r","D drain")
        frame("D","1 active")
        confirm("drain","map drained")
        frame("b")
        frame("\r")
        frame("D","reopen")
        confirm("reopen","map open")
        frame("b")
        frame("\r")
        worker_proposal("stop")
        (home/"new").touch()
        confirm("stop","Worker changed")
        (home/"new").unlink()
        frame("b")
        frame("\r")
        frame("X")
        (home/"missing").touch()
        confirm("stop","Unconfirmed")
        (home/"missing").unlink()
        frame("b")
        frame("\r")
        worker_proposal("stop")
        confirm("stop","worker stopped")
        (home/"stopped").unlink()
        (home/"save-failure").touch()
        frame("b")
        frame("r")
        frame("\r")
        worker_proposal("stop")
        view = confirm("stop","worker stopped")
        assert "History update failed" in " ".join(view.replace("\x1b[K","").split()), view
        (home/".local/state/bridge-blood/actions.json").chmod(0o600)
        (home/"save-failure").unlink()
        (home/"parked").touch()
        (home/"stopped").unlink()
        (home/"hold").touch()
        frame("b")
        frame("j")
        frame("\r")
        parked_target = cli("selected")["targetKey"]
        assert not cli("request-stop",parked_target)["ok"]
        assert not cli("request-resume",target)["ok"]
        assert "Resume refused" in cli("request-resume",parked_target)["error"]
        frame("R","Resume refused")
        (home/"hold").unlink()
        frame("b")
        frame("r")
        frame("\r")
        (home/"journal-hold").touch()
        assert "Resume refused" in cli("request-resume",parked_target)["error"]
        frame("R","Resume refused")
        (home/"journal-hold").unlink()
        (home/"journal-clear").touch()
        assert "Timed out" in worker_proposal("resume")
        confirm("cleared","Ranger reports no hold")
        (home/"journal-clear").unlink()
        confirm("resume","No request sent")
        for queued in (True,False):
            if queued: (home/"queue").touch()
            frame("b")
            frame("r")
            if queued:
                key = json.dumps(["needsYou","acme/tool","9"],separators=(",",":"))
                write_inbox_view(dict(XDG_STATE_HOME=str(home/".local/state")),"Retry fixture",
                                 dict(page="task",source="ranger",host="Fixture",id=key,notice="parked"))
                frame("i","Retry fixture")
                view = frame("R","Timed out")
            else:
                frame("\r")
                view = worker_proposal("resume")
            assert "\x1b[2J" not in view and "Timed out" in view
            confirm("cleared","hold status unknown")
            assert not raw("request-resume",parked_target,"resume")["ok"]
            confirm("resume","resume queued" if queued else "generation 8 started")
            if queued:
                (home/"queue").unlink()
                (home/"queued").unlink()
        records = cli("history","--json")["actions"]
        assert [r["outcome"] for r in records] == ["started","queued","awaiting-receipt","stopped","unconfirmed","open","drained"], records
        assert records[0]["observed"] == "started", records
        frame("b")
        frame("h","ACTION HISTORY")
        frame("r","started")
        frame("j")
        frame("k")
        frame("b")
        assert (home/"calls").read_text().splitlines() == ["drain","drain","stop-node","stop-node","stop-node","resume-node","resume-node"]
        print("PASS · paired pause, resume and stop, pin conflicts, terminal-only approval, gate and worker readback")
    finally:
        os.write(master,b"\x03")
        try: p.wait(timeout=2)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
        os.close(master)

with tempfile.TemporaryDirectory(prefix="controls-") as tmp:
    exercise(Path(tmp).resolve())
