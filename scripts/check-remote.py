"""Read-only two-host trial. Only the fake Rex executable is on the child's PATH."""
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
BIN = Path(os.environ.get("BRIDGE_BIN", ROOT / "bridge_blood")).resolve()
LABEL = "synthetic-laptop"
FAKE = '''import json, sys, time
from pathlib import Path

case = Path("case").read_text()
args = sys.argv[1:]
script = args[3:6] == ["-S","synthetic-laptop","do"]
assert args[:3] == ["--autostart=false", "--timeout", "3s" if script else "1s"]
args = args[3:]
remote = args[:2] == ["-S","synthetic-laptop"]
if remote:
    args = args[2:]
cmd = "do" if script else " ".join(args)
with open("calls","a") as f:
    f.write(("remote " if remote else "local ") + cmd + "\\n")
local_id = "11111111-1111-4111-8111-111111111111"
remote_id = "22222222-2222-4222-8222-222222222222"
sid, bid, wid = "session:"+local_id, "block:"+local_id, "window:"+local_id
server = remote_id if remote else local_id
owner = dict(name="fixture",pid=11)
if cmd == "hosts --json" and not remote:
    row = dict(held=case=="held",host=dict(label="synthetic-laptop",host_id=remote_id))
    if case == "unbound": del row["host"]["host_id"]
    if case == "self": row["host"]["host_id"] = local_id
    if case == "prefix": row["host"]["label"] += "-other"
    data = dict(hosts=[row,row] if case=="duplicate" else [row])
elif cmd == "client ls --json" and not remote:
    data = dict(clients=[dict(info=dict(label="synthetic-laptop"),connection_state="connected",session_ids=[sid])])
elif cmd == "whoami --json":
    if remote and case == "timeout": time.sleep(5)
    data = dict(host_id=local_id if case == "wrong" else server,endpoint="tcp://fixture" if remote or case=="unsafe" else "unix:///local")
elif cmd == "ls --json":
    data = dict(sessions=[] if remote and case == "empty" else [dict(session_id=sid,label="Same")])
elif script:
    assert args[:4]==["do","-s",sid,"-e"] and args[5:]==["sid="+sid,"server="+remote_id,"--json"]
    code=args[4]
    assert sid not in code and remote_id not in code
    assert 'rex.call("session.list_blocks"' in code and 'rex.call("block.method"' in code
    assert 'session_id=sid,block_id=b.block_id' in code
    assert all('read("'+m+'")' in code for m in ("process","program_status","title"))
    assert not any(m in code for m in ("capture","send","input","paste","write","os.execute"))
    record=dict(owner=owner,state="working",updated_at=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()))
    block=dict(host_id=local_id if case=="foreign" else server,block_id=bid,window_id=wid,
               creator_name="com.superlogical.terminal",placement="placed",foreground=owner,
               records=[record],title="Portable job",owner=owner)
    data=dict(session_id=sid,count=1,blocks=[block])
    if case=="swapped": data["session_id"]="session:"+remote_id
    if case=="short": data["count"]=2
    if case=="no_blocks": data=dict(session_id=sid,count=0)
    if case=="no_status":
        del block["records"]
    if case=="shell":
        del block["records"]
        block.update(empty=True,foreground=dict(name="zsh",pid=42))
elif cmd == "block ls -s "+sid+" --json" and not remote:
    data = dict(blocks=[dict(host_id=local_id if case=="foreign" else server,block_id=bid,
        window_id=wid,creator_name="com.superlogical.terminal",placement="placed")])
elif not remote and args[:6] == ["block","call","-s",sid,"-b",bid]:
    record = dict(owner=owner,state="working",updated_at=time.strftime("%Y-%m-%dT%H:%M:%SZ",time.gmtime()))
    data = {"process":dict(foreground=owner),"program_status":dict(records=[record]),
            "title":dict(owner=owner,title="Portable job" if remote else "Local job")}[args[6]]
else:
    raise RuntimeError("unexpected Rex command")
print(json.dumps(data))
'''


def trial(tmp, env, case):
    (tmp/"case").write_text(case)
    (tmp/"calls").write_text("")
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 32, 120, 0, 0))
    proc = subprocess.Popen([BIN, "start"], cwd=tmp, env=env, stdin=slave, stdout=slave)
    try:
        pending = b""
        end = time.monotonic()+10
        while b"\x1b[K\x1b[J" not in pending:
            assert select.select([master], [], [], max(0, end-time.monotonic()))[0], case
            pending += os.read(master, 65536)
        result = json.loads(subprocess.check_output([BIN,"status","--all"], cwd=tmp, env=env, timeout=5))
        impact = json.loads(subprocess.check_output([BIN,"sleep"], cwd=tmp, env=env, timeout=5))
        os.write(master, b"q")
        while b"\x1b[?1049l" not in pending:
            assert select.select([master], [], [], 2)[0]
            pending += os.read(master, 65536)
        assert proc.wait(timeout=3) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=4)
        os.close(slave)
        os.close(master)
    rows = [x for x in result["rows"] if x["source"]=="rex"]
    remote = [x for x in result["coverage"] if x["source"]=="rex" and x["host"]=="Laptop"]
    calls = (tmp/"calls").read_text().splitlines()
    routed = [c for c in calls if c.startswith("remote ")]
    if case == "local":
        assert not remote and "local hosts --json" not in calls
    else:
        expected = "ready" if case in ("good","empty","no_blocks","shell") else "unavailable"
        if case=="no_status": expected="partial"
        assert len(remote)==1 and remote[0]["coverage"] == expected, case
    if case == "local":
        assert not impact["continues"] and not impact["couldStop"]
    if case == "prefix":
        assert "Rex client connected" in remote[0]["message"]
    if case == "good":
        assert any(x["host"]=="Laptop" and x["title"]=="Portable job" for x in rows)
        assert routed == ["remote whoami --json","remote ls --json","remote do"]
        assert [(x["title"],x["executionRole"]) for x in impact["couldStop"]] == [("Portable job","laptop")]
        assert [(x["title"],x["executionRole"]) for x in impact["continues"]] == [("Local job","mini")]
    elif case in ("wrong","timeout"):
        assert routed == ["remote whoami --json"], case
    elif case=="empty":
        assert routed == ["remote whoami --json","remote ls --json"]
    elif case in ("foreign","swapped","short","no_blocks","shell","no_status"):
        assert routed == ["remote whoami --json","remote ls --json","remote do"]
    else:
        assert not routed, case
    if case in ("good","short","no_status"):
        sample_env = {k:v for k,v in env.items() if k != "BRIDGE_INSTANCE"}
        sample = json.loads(subprocess.check_output([BIN,"monitor-sample","read"],cwd=tmp,env=sample_env,timeout=10))
        laptop, = [s for s in sample["sources"] if s["role"] == "laptop"]
        assert laptop["inventoryComplete"] == (case != "short")
        assert laptop["coverage"] == expected
    expected_titles = [] if case=="unsafe" else ["Local job"]
    if case in ("good","no_status"): expected_titles.append("Portable job")
    if case=="shell": assert remote[0]["count"]==1  # Idle shells stay outside the workload.
    assert sorted(row["title"] for row in rows) == expected_titles, (case, [r["title"] for r in rows])


with tempfile.TemporaryDirectory(prefix="bridge-remote-") as scratch:
    tmp = Path(scratch)
    rex = tmp/"rex"
    rex.write_text(f"#!{sys.executable}\n" + FAKE)
    rex.chmod(0o700)
    registry = tmp/"memory/STATE/work.json"
    registry.parent.mkdir(parents=True)
    registry.write_text('{"sessions":{}}')
    env = dict(PATH=scratch, HOME=scratch, XDG_STATE_HOME=scratch, SOMA_HOME=scratch, NO_COLOR="1")
    for case in ("local","good","empty","shell","no_status","no_blocks","short","swapped","held","duplicate","unbound","prefix","self","unsafe","wrong","foreign","timeout","invalid"):
        env["BRIDGE_INSTANCE"] = str(uuid.uuid4())
        if case != "local":
            env["BRIDGE_LAPTOP_REX"] = LABEL if case!="invalid" else "bad;label"
        trial(tmp, env, case)
    invalid = subprocess.run([BIN,"launch","--dry-run"], cwd=ROOT, env=env, capture_output=True)
    assert invalid.returncode == 2
    env["BRIDGE_LAPTOP_REX"] = LABEL
    plan = json.loads(subprocess.check_output([BIN,"launch","--dry-run"], cwd=ROOT, env=env))
    left,right = plan["commands"]
    key = "BRIDGE_LAPTOP_REX="+LABEL
    assert key in left and key not in right
    print("PASS · local default, pinned remote, unavailable cases, timeouts and paired launch")
