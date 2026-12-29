"""Exercise the action log across fresh processes without a live Ranger or dashboard."""
import datetime
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
STAMP = "2026-01-01T00:00:00Z"
MAP = "acme/tool#1"

# Create only the reservation and receipt in this temporary build. History
# lookup and the Ranger readback run through the unmodified production CLI.
FIXTURE = r'''
        if args.len() == 3 && args[0] == "seed" {
            let worker = args[1] != "drain"
            let t = RangerTarget { map:"acme/tool#1",node:args[2].clone(),detail:"private-sentinel" }
            let c = Control { action:match args[1] {
                "stop" => .Stop, "queued" => .Resume, _ => .Drain,
            },generation:if worker { 7 } else { 0 },target:t,config:"private-sentinel" }
            let ticket = history_begin(c)
            if ticket.is_empty() {
                std.sys.Stdio.write_out(history_reservation_error()) ?? return 1
                return 1
            }
            if args[2] == "interrupted" { return 0 }
            let receipt = r#"{"queuedAt":"2026-01-01T00:00:00Z","other":"private-sentinel"}"#
            let result:ActionOutcome = match args[1] { "stop" => .Pending, "queued" => .Queued, _ => .Unconfirmed }
            return if history_finish(ticket,result,receipt) { 0 } else { 1 }
        }
'''

DASHBOARD = r'''
import datetime, json
from pathlib import Path
state = json.loads(Path("dashboard.json").read_text())
if "generatedAt" not in state:
    now = datetime.datetime.now(datetime.timezone.utc)
    state["generatedAt"] = now.isoformat(timespec="milliseconds").replace("+00:00","Z")
print(json.dumps(state)+"200",end="")
'''

RANGER = r'''
import json, sys
from pathlib import Path
with open("calls","a") as out:
    out.write(json.dumps(sys.argv[1:])+"\n")
node = sys.argv[5]
assert sys.argv[1:] == ["journal","--repo","acme/tool","--node",node,
                        "--config",str(Path.cwd()/".config/ranger/ranger.yaml")]
worker = json.loads(Path("worker.json").read_text())
worker["nodeId"] = node
events = json.loads(Path("events.json").read_text())
print(json.dumps(dict(workers=[worker],events=events)))
'''


def exercise(home):
    for source in ROOT.glob("*.blood"):
        text = source.read_text()
        if source.name == "sources.blood":
            assert '"/usr/bin/curl"' in text
            text = text.replace('"/usr/bin/curl"',json.dumps(str(home / "dashboard")))
        if source.name == "main.blood":
            line = "        let args = std.os.args()"
            assert text.count(line) == 1
            text = text.replace(line, line + FIXTURE)
        (home / source.name).write_text(text)
    binary = home / "probe"
    subprocess.run(["blood","build","-o",binary],cwd=home,check=True,timeout=120)
    for path,code in ((home / "dashboard",DASHBOARD),(home / ".local/bin/ranger",RANGER)):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(f"#!{sys.executable}\n"+code)
        path.chmod(0o700)
    config = home / ".config/ranger/ranger.yaml"
    config.parent.mkdir(parents=True)
    config.write_text("private-sentinel")
    calls = home / "calls"
    env = dict(HOME=str(home),PATH=os.environ["PATH"],XDG_STATE_HOME=str(home/"state"))
    log = home / "state/bridge-blood/actions.json"

    def run(*args,code=0,demo=False):
        out = subprocess.run([binary,*args],cwd=home,env=dict(env,BRIDGE_DEMO=str(int(demo))),
                             capture_output=True,timeout=8,text=True)
        assert out.returncode == code,(args,out)
        assert "private-sentinel" not in out.stdout+out.stderr
        return out.stdout

    def history(*args):
        before = log.read_bytes() if log.exists() else None
        result = json.loads(run("history",*args,"--json"))
        assert result["ok"] and (log.read_bytes() if log.exists() else None) == before
        return result["actions"]

    def dashboard(queued=False,drained=False,stale=False):
        entry = dict(key=MAP,repo="acme/tool",nodeId="5",root=1,queuedAt=STAMP)
        state = dict(refreshError=None,refreshing=False,
                     maps=[dict(key=MAP,lane="headless",ok=True,servedOnly=False,walk="full")],
                     gates=dict(drainedMaps=[MAP] if drained else []),
                     resumeQueue=dict(headless=dict(entries=[entry] if queued else [])))
        if stale:
            now = datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(seconds=30)
            state["generatedAt"] = now.isoformat(timespec="milliseconds").replace("+00:00","Z")
        (home / "dashboard.json").write_text(json.dumps(state))

    def worker(generation,status,pid):
        row = dict(repo="acme/tool",root=1,generation=generation,status=status,pid=pid,
                   startedAt="2026-01-01T00:00:01Z",workerPgid=None,outcome="private-sentinel")
        (home / "worker.json").write_text(json.dumps(row))

    assert history() == [] and not log.parent.exists()
    run("history","--json",demo=True,code=2)
    run("history","--id","-1","--json",code=2)
    run("seed","drain","interrupted")
    run("seed","drain","gate")
    assert stat.S_IMODE(log.stat().st_mode) == 0o600
    assert stat.S_IMODE(log.parent.stat().st_mode) == 0o700
    dashboard(drained=True)
    newest,older = history()
    assert older["outcome"] == "awaiting-receipt"
    assert newest["outcome"] == "unconfirmed" and newest["observed"] == "drained"
    dashboard(stale=True)
    assert history()[0]["observed"] == "unknown"
    dashboard()
    assert history()[0]["observed"] == "open"
    assert "now open" in run("history")
    assert not calls.exists()

    (home/"events.json").write_text("[]")
    worker(7,"stop-requested",11)
    for i in range(1,6):
        run("seed","stop",str(i))
    rows = history()
    assert rows[0]["observed"] == "stop-pending" and rows[4]["observed"] == "not-checked"
    assert len(calls.read_text().splitlines()) == 4
    worker(7,"stop-requested",None)
    entry, = history("--id",rows[4]["id"])
    assert entry["nodeId"] == "1" and entry["outcome"] == "pending" and entry["observed"] == "stopped"
    worker(8,"running",21)
    assert history("--id",entry["id"])[0]["observed"] == "superseded"
    assert json.loads(run("history","--id","800","--json",code=1))["error"] == "unknown-action"

    run("seed","queued","5")
    worker(7,"parked",None)
    dashboard(queued=True)
    queued = history()[0]
    assert queued["observed"] == "queued" and queued["queuedAt"] == STAMP
    worker(8,"running",21)
    dashboard()
    assert history("--id",queued["id"])[0]["observed"] == "next-generation-active"
    event = dict(repo="acme/tool",nodeId="5")
    events = [dict(**event,kind="resume-started",detail="resume-node started; run-node pid 21",
                   at="2026-01-01T00:00:02Z"), dict(**event,kind="resume-queued",at=STAMP,
                   detail="resume-node queued for the headless implement lane (map root 1)")]
    (home/"events.json").write_text(json.dumps(events))
    started, = history("--id",queued["id"])
    assert started["outcome"] == "queued" and started["observed"] == "started"
    assert "private-sentinel" not in log.read_text()
    assert all(json.loads(line)[0] == "journal" for line in calls.read_text().splitlines())

    safe = log.read_text()
    assert json.loads(safe)["version"] == 1
    before = calls.read_text()
    future = json.dumps(dict(version=2,actions=[dict(action="future-action")]))
    log.write_text(future)
    assert json.loads(run("history","--json",code=1))["error"] == "unsupported-history-version"
    assert run("history",code=1).strip() == "Unsupported action history version."
    assert run("seed","drain","gate",code=1) == "Unsupported action history version. No request sent."
    assert log.read_text() == future
    for mode,content in ((0o644,safe),(0o600,"bad"),(0o600,"[]"),(0o600,'{"version":1}'),
                         (0o600,safe.replace("acme/tool","--danger/tool"))):
        log.write_text(content)
        log.chmod(mode)
        assert json.loads(run("history","--json",code=1))["error"] == "history-unavailable"
        run("seed","drain","gate",code=1)
        assert log.read_text() == content
    log.unlink()
    other = home / "private"
    other.write_text(safe)
    other.chmod(0o600)
    log.symlink_to(other)
    run("history","--json",code=1)
    run("seed","drain","gate",code=1)
    assert log.is_symlink() and other.read_text() == safe
    log.unlink()
    first = json.loads(safe)["actions"][0]
    log.write_text(json.dumps(dict(version=1,actions=[dict(first,id=str(i)) for i in range(1,257)])))
    log.chmod(0o600)
    run("seed","drain","gate")
    assert [e["id"] for e in json.loads(log.read_text())["actions"]] == [str(i) for i in range(2,258)]
    del env["XDG_STATE_HOME"]
    log = home / ".local/state/bridge-blood/actions.json"
    assert history() == [] and not log.parent.exists()
    run("seed","drain","gate")
    assert history()[0]["id"] == "1" and stat.S_IMODE(log.stat().st_mode) == 0o600
    assert calls.read_text() == before
    print("PASS · versioned private history, interrupted actions, stale gates, exact worker generations, queued start, older ID, no replay")


with tempfile.TemporaryDirectory(prefix="bridge-history-") as tmp:
    exercise(Path(tmp).resolve())
