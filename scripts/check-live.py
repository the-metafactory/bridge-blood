"""Isolated Git projects, live review lifecycle, paired proposals and SSH transport."""
from pty_harness import REDRAW, open_terminal, read_frame, write_inbox_view
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid

ROOT = Path(__file__).resolve().parents[1]
SERVER = "11111111-1111-4111-8111-111111111111"

REX = '''
import json, os, sys
from pathlib import Path
if sys.argv[-2:] == ["whoami","--json"]:
    print(json.dumps(dict(host_id=Path("server").read_text())))
    sys.exit()
assert sys.argv[1:4]==["--timeout","5s","new"]
args=sys.argv[4:]
assert "--shell=none" in args and args[args.index("--cwd")+1]==str(Path.cwd()/"repos"/"Test project")
assert args[args.index("--")+1:][:5]==["/usr/bin/env","-u","BRIDGE_INSTANCE","-u","BRIDGE_EXPECT_PAIR"]
with open("starts","a") as f: print(json.dumps(args),file=f)
print(json.dumps(dict(session_id="session:"+server,initial_windows=[dict(block_ids=["block:"+server])])))
'''

LOCAL_TURN = """
    let host = "SERVER"
    let pane = Pane {server:host.clone(),session:"session:$host",window:"window:$host",block:"block:$host"}
    let item = Obs {source:"rex",id:"task-id",host:"Fixture",state:.Review,foreground_pid:42,
        session_id:pane.session.clone(),pane,updated_at:"2026-01-01T00:00:00Z",monitor_status:"done",
        directory:REPOSITORY}
    let fixtures:Vec<Reading> = [Reading {source:"rex",host:"Fixture",coverage:.Ready,items:[item]}]
    fixtures
"""

SSH = '''
import sys,os,json
from pathlib import Path
args=sys.argv[1:]
assert args[-3:-1]==["--","laptop"] and "-oStrictHostKeyChecking=yes" in args and "-t" in args
assert args[-1].endswith("remote-start "+server)
Path("ssh-called").touch()
os.execv("./probe",["./probe","remote-start",server])
'''

class Fixture:
    def __init__(self, home):
        self.home = home
        self.build()
        self.env = dict(HOME=str(home), PATH=str(home)+":/usr/bin:/bin",NO_COLOR="1",
                        BRIDGE_INSTANCE=str(uuid.uuid4()), XDG_STATE_HOME=str(home/"state"))
        self.repo = home/"repos"/"Test project"
        self.repo.mkdir(parents=True)
        (home/"server").write_text(SERVER)
        (home/".local/bin").mkdir(parents=True)
        (home/".local/bin/codex").touch()
        for name,body in [("rex",REX),("ssh",SSH)]:
            path=home/name
            path.write_text(f"#!{sys.executable}\nserver={SERVER!r}\n"+body)
            path.chmod(0o700)
        self.git("init","-q")
        self.sha=self.commit("Initial scope")
        (home/"repos"/"alias").symlink_to(self.repo)
        self.starts=home/"starts"

    def build(self):
        reading = LOCAL_TURN.replace("SERVER",SERVER).replace("REPOSITORY",json.dumps(str(self.home/"repos"/"Test project")))
        for src in ROOT.glob("*.blood"):
            text=src.read_text()
            if src.name=="remote.blood":
                assert '"/usr/bin/ssh"' in text
                text=text.replace('"/usr/bin/ssh"',json.dumps(str(self.home/"ssh")))
            if src.name=="inbox_open.blood":
                text=text.replace("    live(read_pair(),label)",reading)
            if src.name=="terminal.blood":
                # Widen the gap after the draw. No key sent after a whole frame may get lost in it.
                gate="            w.list_presented = visible"
                assert text.count(gate)==1
                text=text.replace(gate,"            { let gap = std.sys.Clock.now()+50000000; while std.sys.Clock.now() < gap { } }\n"+gate)
                text=text.replace("else { live(pair) }",'else if (std.os.env("FIXTURE_PROJECT") ?? "") == "1" { '+reading+' } else { let fixtures:Vec<Reading> = [Reading {source:"rex",coverage:.Unavailable}]; fixtures }')
            (self.home/src.name).write_text(text)
        subprocess.run(["blood","build","-o","probe"],cwd=self.home,check=True)

    def git(self,*args):
        return subprocess.check_output(["/usr/bin/git","-c","core.hooksPath=/dev/null","-c","user.name=Fixture",
            "-c","user.email=fixture@example.org",*args],cwd=self.repo,env=self.env,text=True).strip()

    def commit(self,subject):
        self.git("commit","-q","--allow-empty","-m",subject)
        return self.git("rev-parse","HEAD")

    def run(self,*args,code=0,demo=False):
        r=subprocess.run(["./probe",*args],cwd=self.home,env=dict(self.env,BRIDGE_DEMO=str(int(demo))),
                         stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=12)
        assert r.returncode==code,(args,r)
        return r.stdout

    def open(self,*args):
        self.master,slave=open_terminal(26, 110)
        self.proc=subprocess.Popen(["./probe",*args],cwd=self.home,env=self.env,stdin=slave,stdout=slave,stderr=slave)
        os.close(slave)

    def frame(self,expected,key="",end=REDRAW):
        return read_frame(self.master, expected, key, end)

    def close(self,code=0):
        try: assert self.proc.wait(timeout=5)==code
        finally:
            if self.proc.poll() is None: self.proc.kill()
            os.close(self.master)

    def projects(self):
        root=self.repo.parent
        project,=json.loads(self.run("projects",root,"--json"))
        assert (project["path"],project["revision"],project["evidence"])==(str(self.repo),self.sha,"Initial scope")
        self.run("projects","--start",self.repo,self.sha,code=1)
        self.run("handoff","--review",self.repo,self.sha,code=2,demo=True)
        self.open("projects","--start",self.repo,self.sha)
        self.frame("Type start",end=b"cancel: ")
        self.sha=self.commit("Changed after preview")
        os.write(self.master,b"start\n")
        self.close(1)
        assert not self.starts.exists()
        self.open("projects","--start",self.repo,self.sha)
        self.frame("Type start",end=b"cancel: ")
        os.write(self.master,b"start\n")
        self.close()
        assert len(self.starts.read_text().splitlines())==1

    def propose_and_launch(self):
        self.open("start")
        self.frame("BRIDGE")
        def propose():
            result=json.loads(self.run("request-review",self.repo,self.sha))
            assert result["state"]=="awaiting-operator" and not result["sent"]
            self.frame("IVY PROPOSAL")
            return result["requestId"]
        propose()
        self.frame("IVY PROPOSAL","yy")
        self.frame("Cancelled","b")
        assert len(self.starts.read_text().splitlines())==1
        approved = propose()
        self.frame("Session created","y")
        assert "rex unavailable" in self.frame("FOLLOW-UPS","u")
        self.frame("","q",end=b"\x1b[?1049l")
        self.close()
        rows=self.starts.read_text().splitlines()
        assert len(rows)==2
        args=json.loads(rows[-1])
        assert args[args.index("--sandbox")+1]=="read-only" and self.sha in args[-1]
        report=Path(args[args.index("--output-last-message")+1])
        request=report.stem
        assert request==approved and report.stat().st_mode & 0o777 == 0o600
        schema=json.loads(Path(args[args.index("--output-schema")+1]).read_text())
        assert set(schema["required"])=={"revision","tests","correctness","verdict","evidence"}
        return request, report, rows

    def observe(self, request):
        raw=self.run("followups","--id",request,"--json")
        assert "sentinel" not in raw
        row,=json.loads(raw)["items"]
        assert row["owner"]=="session:"+SERVER and row["revision"]==self.sha
        return row

    def check_report_states(self, request, report):
        assert "no report" in self.observe(request)["evidence"]
        record=report.with_suffix(".json")
        data=json.loads(record.read_text())
        data["at"]-=90000000
        record.write_text(json.dumps(data))
        assert self.observe(request)["overdue"]
        result=dict(revision="0"*40,correctness="sentinel",tests="Covered",evidence="src:9",verdict="OK")
        report.write_text(json.dumps(result))
        assert "mismatch" in self.observe(request)["evidence"]
        self.run("handoff","--verify",request,code=1)
        result["revision"]=self.sha
        report.write_text(json.dumps(result))
        self.open("start")
        self.frame("reviews ready 1")
        write_inbox_view(self.env,"Review ready",dict(page="record",id=request))
        self.frame("Review ready","i")
        self.frame("sentinel","\r")
        self.frame("BRIDGE / INBOX","b")
        self.frame("","q",end=b"\x1b[?1049l")
        self.close()
        assert json.loads(record.read_text())==data
        assert "unverified" in self.observe(request)["status"] and not self.observe(request)["overdue"]

    def check_verification(self, request, report):
        self.commit("Advance HEAD")
        assert "changed or unavailable" in self.run("handoff","--report",request)
        self.open("handoff","--verify",request)
        self.frame("sentinel",end=b"cancel: ")
        os.write(self.master,b"verify\n")
        self.close()
        report.write_text("replaced")
        assert self.observe(request)["status"]=="verified"
        assert "sentinel" in self.run("handoff","--report",request)

    def check_record_review(self, request):
        path, view = write_inbox_view(self.env,"Review ready",dict(page="record",id=request))
        before = self.starts.read_text()
        self.open("start")
        self.frame("BRIDGE")
        self.frame("V review","i")
        self.frame("INBOX PROPOSAL","V")
        self.frame("INBOX PROPOSAL","yy")
        self.frame("HELP","?")
        self.frame("HELP","y")
        self.frame("INBOX PROPOSAL","?")
        assert self.starts.read_text()==before
        self.frame("Cancelled","b")
        self.frame("INBOX PROPOSAL","V")
        view["rows"][0]["ref"] = "a"*32+".2"
        path.write_text(json.dumps(view))
        self.frame("Alert or project changed","y")
        assert self.starts.read_text()==before

    def check_delegation(self):
        before = self.starts.read_text()
        self.frame("INBOX PROPOSAL","F")
        self.frame("Enter preview","\r")
        self.frame("Cancelled","\x1b")
        assert self.starts.read_text()==before
        self.frame(self.sha,"F")
        task = "Check tests for --flag $(false) | cat"
        self.frame(task,task)
        self.frame("HELP","\x07")
        self.frame(task,"?")
        self.frame("Enter preview","\ry")
        assert "y start once" in self.frame(task,"\r")
        assert self.starts.read_text()==before
        self.frame("Session created","y")
        args=json.loads(self.starts.read_text().splitlines()[-1])
        assert args[-6:]==["--sandbox","read-only","--ask-for-approval","never","--",task]
        assert len(self.starts.read_text().splitlines())==len(before.splitlines())+1

    def check_turn_review(self):
        before = self.starts.read_text()
        link=dict(page="task",source="rex",id="task-id",session="session:"+SERVER,pid=42,question=False,
                  status="done",at=1767225600000,project=str(self.repo))
        write_inbox_view(self.env,"Turn finished",link)
        self.frame("Turn finished","r")
        self.frame(self.sha,"V")
        (self.home/"server").write_text(str(uuid.uuid4()))
        self.frame("Alert or project changed","y")
        (self.home/"server").write_text(SERVER)
        self.frame(self.sha,"V")
        self.frame("Session created","y")
        args=json.loads(self.starts.read_text().splitlines()[-1])
        assert args[args.index("--sandbox")+1]=="read-only" and self.sha in args[-1]
        assert len(self.starts.read_text().splitlines())==len(before.splitlines())+1
        self.frame("","q",end=b"\x1b[?1049l")
        self.close()

    def cockpit(self):
        self.env["FIXTURE_PROJECT"]="1"
        self.sha=self.git("rev-parse","HEAD")
        self.open("start")
        self.frame("BRIDGE")
        self.frame("BRIDGE / PROJECTS","P")
        self.frame(self.sha,"V")
        self.frame("Cancelled","b")
        self.frame("Enter preview","N")
        self.frame("workspace-write","\t")
        task = "Implement the test fixture"
        self.frame(task,task)
        self.frame("y start once","\r")
        self.frame("Session created","y")
        args=json.loads(self.starts.read_text().splitlines()[-1])
        assert args[-6:]==["--sandbox","workspace-write","--ask-for-approval","on-request","--",task]
        self.frame("BRIDGE / PROJECTS","r")
        self.frame(self.sha,"V")
        self.sha=self.commit("Checkout changed")
        self.frame("Project changed","y")
        self.frame("","q",end=b"\x1b[?1049l")
        self.close()

    def handoff(self):
        request, report, rows = self.propose_and_launch()
        self.check_report_states(request, report)
        assert self.starts.read_text().splitlines()==rows
        self.check_record_review(request)
        self.check_delegation()
        self.check_turn_review()
        self.check_verification(request, report)

    def remote(self):
        for name,server in [("-oProxyCommand=bad",SERVER),("laptop",SERVER+";bad")]:
            self.open("remote",name,server)
            self.close(1)
        assert not (self.home/"ssh-called").exists()
        self.open("remote-start",str(uuid.uuid4()))
        self.close(1)
        self.open("remote","laptop",SERVER)
        self.frame("REMOTE · "+SERVER)
        self.frame("","q",end=b"\x1b[?1049l")
        self.close()
        assert (self.home/"ssh-called").exists()

if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="bridge-live-") as tmp:
        fixture=Fixture(Path(tmp).resolve())
        fixture.projects()
        fixture.handoff()
        fixture.remote()
        fixture.cockpit()
        print("PASS · project discovery, changed HEAD, Rex launch, paired approval, review lifecycle and pinned remote")
