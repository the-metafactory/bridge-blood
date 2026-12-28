"""Private editor and CLI round trip. Only synthetic inventory and a fake Rex are used."""
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import shutil
import struct
import subprocess
import sys
import tempfile
import termios
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]

# Replace the inventory call in a private build so neither real terminals nor the
# dashboard are queried. Keep the production input loop, socket and freshness check.
READING = '''
    let host = "11111111-1111-4111-8111-111111111111"
    let pane = Pane {server:host.clone(), session:"session:$host",window:"window:$host",block:"block:$host"}
    let record = Obs {source:"rex", title:"Synthetic", id:"fixture", state:"decision", host:"Fixture",
        agent:"Claude", foreground_name:"claude", foreground_pid:11, pending_questions:true, pane,
        updated_at:"2026-10-01T04:00:00Z"}
    let data: Vec<Reading> = [Reading {source:"rex",host:"Fixture",coverage:"ready",items:[record]}]
'''

FAKE = r'''
import json, sys
from pathlib import Path
a = sys.argv[4:]
host = "11111111-1111-4111-8111-111111111111"
sid,wid,bid = "session:"+host, "window:"+host, "block:"+host
if a == ["whoami","--json"]:
    out = dict(host_id=host,endpoint="unix:///fixture")
elif a == ["block","inspect","-s",sid,"-w",wid,bid,"--json"]:
    out = dict(session_id=sid,block=dict(host_id=host,block_id=bid,window_id=wid,
        placement="placed",creator_name="com.superlogical.terminal"))
elif a == ["block","call","-s",sid,"-b",bid,"process","{}"]:
    out = dict(foreground=dict(name="claude",pid=11))
elif a[:4] == ["do","-s",sid,"-e"] and 'read("format"' in a[4]:
    marker = "replacement" if Path("changed").exists() else "fixture-question"
    text = "⏺ Done.\nQuestions for you\n- Q28: Should I publish "+marker+"?\n- Q29: Should I include tests?\n────────\n❯"
    out = dict(session=sid,block=bid,pid=11,text=text)
    if any(x.startswith("at=") for x in a): out["at"] = "2026-10-01T04:00:00Z"
else:
    Path("unexpected").touch()
    raise SystemExit(1)
print(json.dumps(out))
'''


def exercise(tmp):
    for src in ROOT.glob("*.blood"):
        shutil.copyfile(src, tmp/src.name)
    app = tmp/"terminal.blood"
    line = "    let data = if w.demo { demo(w.online) } else { live(pair) }"
    source = app.read_text()
    assert source.count(line) == 1
    app.write_text(source.replace(line, READING))
    binary = tmp/"bridge_blood"
    subprocess.run(["blood","build","-o",binary], cwd=tmp, check=True, timeout=90)
    rex = tmp/"rex"
    rex.write_text("#!" + sys.executable + "\n" + FAKE)
    rex.chmod(0o700)
    instance = str(uuid.uuid4())
    env = dict(PATH=str(tmp), HOME=str(tmp), XDG_STATE_HOME=str(tmp), NO_COLOR="1",
               BRIDGE_INSTANCE=instance, BRIDGE_DEMO="0")
    master, slave = pty.openpty()
    fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack("HHHH",28,47,0,0))
    proc = subprocess.Popen([binary,"start"], env=env, cwd=tmp, stdin=slave, stdout=slave, stderr=slave)

    def frame(key=b""):
        if key:
            os.write(master,key)
        buf = b""
        deadline = time.monotonic()+8
        marker = b"\x1b[?1049l" if key == b"q" else b"\x1b[J"
        while marker not in buf:
            assert select.select([master],[],[],max(0,deadline-time.monotonic()))[0], (key,proc.poll())
            buf += os.read(master,65536)
        return buf.decode()

    def cli(*args, body=b"", ok=True, demo=False):
        options = {**env, "BRIDGE_DEMO":"1"} if demo else env
        res = subprocess.run([binary,*args],env=options,cwd=tmp,input=body,capture_output=True,timeout=8)
        data = json.loads(res.stdout)
        assert data["ok"] == ok and (res.returncode == 0) == ok, (args,data.get("error"))
        return data

    def offer(request, answers, ok=False):
        body = json.dumps(dict(requestId=request,answers=answers)).encode()
        return cli("draft-offer",body=body,ok=ok)

    def private():
        for args in [("status",),("status","--all"),("status","--brief"),("selected",),("inspect",),("sleep",)]:
            result = json.dumps(cli(*args))
            for text in ["fixture-question","fixture-answer","requestId","draft_requested"]:
                assert text not in result, args

    try:
        assert "Synthetic" in frame()
        cli("draft-request",ok=False)
        assert "fixture-question" in frame(b"\r")
        assert "ANSWER QUESTIONS" in frame(b"a")
        cli("draft-request",ok=False)
        assert "WAITING FOR IVY" in frame(b"i")
        cli("draft-request",demo=True,ok=False)
        private()
        first = cli("draft-request")
        assert first["targetKey"] == cli("selected")["item"]["key"]
        assert first["agent"] == "Claude" and first["host"] == "Fixture"
        assert len(first["questions"]) == 2 and "fixture-question" in first["questions"][0]
        cli("draft-request",ok=False)
        assert "ANSWER QUESTIONS" in frame(b"b")
        answers = ["fixture-answer","Hold."]
        offer(first["requestId"],answers)
        frame(b"i")
        second = cli("draft-request")
        assert first["requestId"] != second["requestId"]
        (tmp/"changed").touch()
        assert offer(second["requestId"],answers)["error"] == "stale-request"
        assert "ANSWER QUESTIONS" in frame()
        (tmp/"changed").unlink()
        frame(b"i")
        offer(second["requestId"],answers)
        latest = cli("draft-request")["requestId"]
        offer(first["requestId"],answers)
        offer(latest,["wrong count"])
        offer(latest,["x"*513,"No"])
        cli("draft-offer","unexpected",ok=False)
        cli("draft-offer",body=b"x"*32769,ok=False)
        duplicate = ('{"requestId":"' + latest + '","answers":["A","B"],"answers":["C","D"]}').encode()
        cli("draft-offer", body=duplicate, ok=False)
        assert offer(latest,answers,ok=True)["sent"] is False
        assert "fixture-answer" in frame()
        offer(latest,answers)
        private()
        frame(b"!")
        assert "ANSWER 2/2" in frame(b"\r")
        review = frame(b"\r")
        assert "UNSENT REPLY" in review and "fixture-answer!" in review
        frame(b"b")
        frame(b"b")
        frame(b"b")
        assert "BRIDGE" in frame(b"\x1b")
        frame(b"q")
        assert proc.wait(timeout=5) == 0
        assert not (tmp/"unexpected").exists()
        assert not Path("/tmp/bridge-blood-"+instance).exists()
        for path in tmp.rglob("*"):
            if path.is_file() and path != binary:
                assert b"fixture-answer" not in path.read_bytes()
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
        os.close(master)
        os.close(slave)


with tempfile.TemporaryDirectory(prefix="bridge-drafts-") as tmp:
    exercise(Path(tmp))
    print("PASS · paired draft request, cancellation, changed questions, privacy, editing and replay")
