"""Exercise the production keyboard and paired socket with isolated Ranger fixtures."""
import fcntl
import json
import os
from pathlib import Path
import pty
import select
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
    reason = dict(detail="Timed out\x1b[2J",**{"class":"transient"})
    notice = dict(**base,key=key,endedAt=stamp,title="Test",reason=reason,queued=None,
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
    env = dict(HOME=str(home),PATH=os.environ["PATH"],BRIDGE_INSTANCE=str(uuid.uuid4()),NO_COLOR="1")
    master,slave = pty.openpty()
    fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack("HHHH",20,47,0,0))
    p = subprocess.Popen([exe],env=env,cwd=home,stdin=slave,stdout=slave,stderr=slave)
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
        res = subprocess.run([exe,*args],cwd=home,env=env,capture_output=True,timeout=8)
        return json.loads(res.stdout)
    def confirm(word,want):
        for letter in word: frame(letter)
        frame("\r",want)
    try:
        frame()
        target = cli("selected")["targetKey"]
        assert not cli("request-pause","wrong")["ok"]
        proposal = cli("request-pause",target)
        assert proposal == dict(ok=True,sent=False,map="acme/tool#1",state="awaiting-operator"), proposal
        frame(want="Ivy proposal")
        assert not cli("request-pause",target)["ok"]
        frame("drain\r")
        assert not (home/"calls").exists()
        frame("\x1b")
        frame("\r","D drain")
        frame("D","1 active")
        confirm("drain","map drained")
        frame("b")
        frame("\r")
        frame("D","reopen")
        confirm("reopen","map open")
        frame("b")
        frame("\r")
        frame("X","generation 7")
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
        frame("X")
        confirm("stop","worker stopped")
        (home/"parked").touch()
        (home/"stopped").unlink()
        (home/"hold").touch()
        frame("b")
        frame("j")
        frame("\r")
        frame("R","Resume refused")
        (home/"hold").unlink()
        frame("b")
        frame("r")
        frame("\r")
        (home/"journal-hold").touch()
        frame("R","Resume refused")
        (home/"journal-hold").unlink()
        (home/"journal-clear").touch()
        frame("R","Timed out")
        confirm("cleared","Ranger reports no hold")
        (home/"journal-clear").unlink()
        confirm("resume","No request sent")
        for queued in (True,False):
            if queued: (home/"queue").touch()
            frame("b")
            frame("r")
            frame("\r")
            assert "\x1b[2J" not in frame("R","Timed out")
            confirm("cleared","hold status unknown")
            confirm("resume","resume queued" if queued else "generation 8 started")
            if queued:
                (home/"queue").unlink()
                (home/"queued").unlink()
        assert (home/"calls").read_text().splitlines() == ["drain","drain","stop-node","stop-node","resume-node","resume-node"]
        print("PASS · paired proposal, drain, reopen, changed generation, stop readback, hold, queue and start")
    finally:
        os.write(master,b"\x03")
        try: p.wait(timeout=2)
        except subprocess.TimeoutExpired:
            p.kill()
            p.wait()
        os.close(master)

with tempfile.TemporaryDirectory(prefix="controls-") as tmp:
    exercise(Path(tmp).resolve())
