"""Exercise local mailbox state, escalation and checkout inspection in isolation."""
import contextlib
import io
import json
import os
from pathlib import Path
import pty
import subprocess
import sys
import tempfile
import uuid
from unittest.mock import patch

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"monitor"))
import changes
import peer as mailbox
import storage
a,b,c = ["block:"+str(uuid.uuid4()) for _ in range(3)]
with tempfile.TemporaryDirectory() as tmp:
    repo = Path(tmp).resolve()
    env = dict(HOME=tmp,PATH="/usr/bin:/bin",XDG_STATE_HOME=tmp)
    command = [str(root/"bridge_blood"),"peer"]
    def peer(actor,*args,fail=False):
        result = subprocess.run([*command,*args],env=dict(env,REX_BLOCK=actor),capture_output=True)
        assert (result.returncode!=0)==fail, (result.returncode,result.stderr)
        if not fail:
            return json.loads(result.stdout)
    for key in ("BRIDGE_DEMO","BRIDGE_INSTANCE"):
        restricted = {**env, key:"1"}
        refused = subprocess.run([*command,"list"], env=restricted, capture_output=True)
        assert refused.returncode == 2 and b"live terminal" in refused.stderr
        help_result = subprocess.run([*command,"--help"], env=restricted, capture_output=True)
        assert help_result.returncode == 0 and b"ask" in help_result.stdout

    # Probe the actual mailbox lock while a message is being read.
    class SlowInput:
        def readline(self, limit):
            with storage.lock("peer.lock",wait=False):
                return "Mailbox available\n"

    def via_stdin(actor, *args):
        out = io.StringIO()
        with patch("sys.stdin", SlowInput()), patch.dict(os.environ, REX_BLOCK=actor), contextlib.redirect_stdout(out):
            mailbox.main([*args, "-"])
        return json.loads(out.getvalue())

    state = repo/"isolated-lock-test"
    with patch.object(storage, "BASE", state), patch.object(storage, "ROOT", state/"bridge-blood/monitor"):
        first = via_stdin(a,"ask",b)
        assert via_stdin(b,"answer",first["id"])["answer"] == "Mailbox available"
        second = via_stdin(b,"ask",a)
        assert via_stdin(a,"hold",second["id"])["state"] == "held"

    one = peer(a,"ask",b,"Can I ship?")["id"]
    peer(c,"answer",one,"yes",fail=True)
    peer(b,"hold",one,"Requires human review")
    assert one in peer("","held")["text"]
    peer(b,"answer",one,"yes",fail=True)
    peer(a,"resolve",one,fail=True)
    master,slave=pty.openpty()
    with subprocess.Popen([*command,"resolve",one],env=env,stdin=slave,stdout=slave) as child:
        os.write(master,b"Hold for review\ny\n")
        assert child.wait(timeout=4)==0
    os.close(master)
    os.close(slave)
    record = peer(a,"list")[0]
    assert record["answeredBy"]=="operator" and record["answer"]=="Hold for review"
    two=peer(b,"ask",a,"Which tests?","--can-continue")
    assert not two["blocking"]
    assert peer(a,"answer",two["id"],"Use fixtures")["answeredBy"]==a
    peer(a,"answer",two["id"],"Duplicate",fail=True)
    assert peer(c,"list")==[]
    assert "No questions" in peer("","held")["text"]
    def git(*args):
        subprocess.run(["/usr/bin/git",*args],env=env,cwd=repo,check=True,capture_output=True)
    git("init")
    (repo/"sample").write_text("first\n")
    git("add","sample")
    git("-c","user.name=Test","-c","user.email=test@example.com","commit","-m","base")
    head = changes.git(repo, "rev-parse", "HEAD").decode().strip()
    git("update-index", "--add", "--cacheinfo", "160000,"+head+",vendor")
    (repo/"vendor").mkdir()
    git("-c","user.name=Test","-c","user.email=test@example.com","commit","-m","submodule")
    (repo/"sample").chmod(0o755)
    mode = changes.compare(repo,set())
    assert "Mode 100644 → 100755" in mode and "1 tracked files changed · 0 skipped" in mode
    (repo/"sample").unlink()
    (repo/"sample").mkdir()
    assert "1 skipped" in changes.compare(repo,set())
    (repo/"sample").rmdir()
    (repo/"sample").write_text("second\nAPI_KEY=hiddenvalue\n")
    (repo/"added").write_text("new file\n")
    git("add","added")
    hook = repo/"monitor-hook"
    hook.write_text("#!/bin/sh\ntouch hook-called\n")
    hook.chmod(0o700)
    git("config","core.fsmonitor",str(hook))
    view=changes.compare(repo,{"sample"})
    assert not (repo/"hook-called").exists()
    assert "vendor" not in view and "0 skipped" in view
    assert "Turn file · sample" in view and "Checkout · added" in view
    assert "+second" in view and "-first" in view and "hiddenvalue" not in view
    (repo/"sample").unlink()
    (repo/"sample").symlink_to(repo/"added")
    assert "1 skipped" in changes.compare(repo,set())
print("Verified peer attribution, escalation, operator resolution, duplicate refusal, diff scope, masking and symlinks")
