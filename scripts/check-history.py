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


def build(home):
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
    dashboard = home / "dashboard"
    dashboard.write_text(f"#!{sys.executable}\n"+DASHBOARD)
    dashboard.chmod(0o700)
    return binary


class Fixture:
    def __init__(self, home, binary):
        self.binary = binary
        self.home = home
        ranger = home / ".local/bin/ranger"
        ranger.parent.mkdir(parents=True)
        ranger.write_text(f"#!{sys.executable}\n"+RANGER)
        ranger.chmod(0o700)
        config = home / ".config/ranger/ranger.yaml"
        config.parent.mkdir(parents=True)
        config.write_text("private-sentinel")
        self.calls = home / "calls"
        self.env = dict(HOME=str(home),PATH=os.environ["PATH"],XDG_STATE_HOME=str(home/"state"))
        self.log = home / "state/bridge-blood/actions.json"

    def invoke(self, *args,code=0,demo=False):
        out = subprocess.run([self.binary,*args],cwd=self.home,env=dict(self.env,BRIDGE_DEMO=str(int(demo))),
                             capture_output=True,timeout=8,text=True)
        assert out.returncode == code,(args,out)
        assert "private-sentinel" not in out.stdout+out.stderr
        return out.stdout

    def history(self, *args):
        before = self.log.read_bytes() if self.log.exists() else None
        result = json.loads(self.invoke("history",*args,"--json"))
        assert result["ok"] and (self.log.read_bytes() if self.log.exists() else None) == before
        return result["actions"]

    def dashboard(self, queued=False,drained=False,stale=False):
        entry = dict(key=MAP,repo="acme/tool",nodeId="5",root=1,queuedAt=STAMP)
        state = dict(refreshError=None,refreshing=False,
                     maps=[dict(key=MAP,lane="headless",ok=True,servedOnly=False,walk="full")],
                     gates=dict(drainedMaps=[MAP] if drained else []),
                     resumeQueue=dict(headless=dict(entries=[entry] if queued else [])))
        if stale:
            now = datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(seconds=30)
            state["generatedAt"] = now.isoformat(timespec="milliseconds").replace("+00:00","Z")
        (self.home / "dashboard.json").write_text(json.dumps(state))

    def worker(self, generation,status,pid):
        row = dict(repo="acme/tool",root=1,generation=generation,status=status,pid=pid,
                   startedAt="2026-01-01T00:00:01Z",workerPgid=None,outcome="private-sentinel")
        (self.home / "worker.json").write_text(json.dumps(row))

    def check_gates(self):
        assert self.history() == [] and not self.log.parent.exists()
        self.invoke("history","--json",demo=True,code=2)
        self.invoke("history","--id","-1","--json",code=2)
        self.invoke("seed","drain","interrupted")
        self.invoke("seed","drain","gate")
        assert stat.S_IMODE(self.log.stat().st_mode) == 0o600
        assert stat.S_IMODE(self.log.parent.stat().st_mode) == 0o700
        self.dashboard(drained=True)
        newest,older = self.history()
        assert older["outcome"] == "awaiting-receipt"
        assert newest["outcome"] == "unconfirmed" and newest["observed"] == "drained"
        self.dashboard(stale=True)
        assert self.history()[0]["observed"] == "unknown"
        self.dashboard()
        assert self.history()[0]["observed"] == "open"
        assert "now open" in self.invoke("history")
        assert not self.calls.exists()

    def check_stops(self):
        self.dashboard()
        (self.home/"events.json").write_text("[]")
        self.worker(7,"stop-requested",11)
        for i in range(1,6):
            self.invoke("seed","stop",str(i))
        rows = self.history()
        assert rows[0]["observed"] == "stop-pending" and rows[4]["observed"] == "not-checked"
        assert len(self.calls.read_text().splitlines()) == 4
        self.worker(7,"stop-requested",None)
        entry, = self.history("--id",rows[4]["id"])
        assert entry["nodeId"] == "1" and entry["outcome"] == "pending" and entry["observed"] == "stopped"
        self.worker(8,"running",21)
        assert self.history("--id",entry["id"])[0]["observed"] == "superseded"
        assert json.loads(self.invoke("history","--id","800","--json",code=1))["error"] == "unknown-action"
        assert all(json.loads(line)[0] == "journal" for line in self.calls.read_text().splitlines())

    def check_resume(self):
        (self.home/"events.json").write_text("[]")
        self.invoke("seed","queued","5")
        self.worker(7,"parked",None)
        self.dashboard(queued=True)
        queued = self.history()[0]
        assert queued["observed"] == "queued" and queued["queuedAt"] == STAMP
        self.worker(8,"running",21)
        self.dashboard()
        assert self.history("--id",queued["id"])[0]["observed"] == "next-generation-active"
        event = dict(repo="acme/tool",nodeId="5")
        events = [dict(**event,kind="resume-started",detail="resume-node started; run-node pid 21",
                       at="2026-01-01T00:00:02Z"), dict(**event,kind="resume-queued",at=STAMP,
                       detail="resume-node queued for the headless implement lane (map root 1)")]
        (self.home/"events.json").write_text(json.dumps(events))
        started, = self.history("--id",queued["id"])
        assert started["outcome"] == "queued" and started["observed"] == "started"
        assert "private-sentinel" not in self.log.read_text()
        assert all(json.loads(line)[0] == "journal" for line in self.calls.read_text().splitlines())

    def check_refusals(self):
        self.invoke("seed","drain","gate")
        safe = self.log.read_text()
        assert json.loads(safe)["version"] == 1
        assert not self.calls.exists()
        future = json.dumps(dict(version=2,actions=[dict(action="future-action")]))
        self.log.write_text(future)
        assert json.loads(self.invoke("history","--json",code=1))["error"] == "unsupported-history-version"
        assert self.invoke("history",code=1).strip() == "Unsupported action history version."
        assert self.invoke("seed","drain","gate",code=1) == "Unsupported action history version. No request sent."
        assert self.log.read_text() == future
        for mode,content in ((0o644,safe),(0o600,"bad"),(0o600,"[]"),(0o600,'{"version":1}'),
                             (0o600,safe.replace("acme/tool","--danger/tool"))):
            self.log.write_text(content)
            self.log.chmod(mode)
            assert json.loads(self.invoke("history","--json",code=1))["error"] == "history-unavailable"
            self.invoke("seed","drain","gate",code=1)
            assert self.log.read_text() == content
        self.log.unlink()
        other = self.home / "private"
        other.write_text(safe)
        other.chmod(0o600)
        self.log.symlink_to(other)
        self.invoke("history","--json",code=1)
        self.invoke("seed","drain","gate",code=1)
        assert self.log.is_symlink() and other.read_text() == safe
        self.log.unlink()
        assert not self.calls.exists()

    def check_rotation(self):
        self.invoke("seed","drain","gate")
        first = json.loads(self.log.read_text())["actions"][0]
        self.log.write_text(json.dumps(dict(version=1,actions=[dict(first,id=str(i)) for i in range(1,257)])))
        self.log.chmod(0o600)
        self.invoke("seed","drain","gate")
        assert [e["id"] for e in json.loads(self.log.read_text())["actions"]] == [str(i) for i in range(2,258)]
        assert not self.calls.exists()

    def check_default_path(self):
        del self.env["XDG_STATE_HOME"]
        self.log = self.home / ".local/state/bridge-blood/actions.json"
        assert self.history() == [] and not self.log.parent.exists()
        self.invoke("seed","drain","gate")
        self.dashboard()
        assert self.history()[0]["id"] == "1" and stat.S_IMODE(self.log.stat().st_mode) == 0o600
        assert not self.calls.exists()

if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="bridge-history-") as tmp:
        root = Path(tmp).resolve()
        probe = build(root)
        for check in (Fixture.check_gates, Fixture.check_stops, Fixture.check_resume,
                      Fixture.check_refusals, Fixture.check_rotation, Fixture.check_default_path):
            home = root / check.__name__
            check(Fixture(home, probe))
            print("PASS ·", check.__name__)
