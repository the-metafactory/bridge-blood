"""Exercise local mailbox state, escalation and checkout inspection in isolation."""
import json
import os
from pathlib import Path
import pty
import subprocess
import sys
import tempfile
import uuid

root = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"monitor"))
import changes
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
    (repo/"sample").write_text("second\nAPI_KEY=hiddenvalue\n")
    (repo/"added").write_text("new file\n")
    git("add","added")
    view=changes.compare(repo,{"sample"})
    assert "Turn file · sample" in view and "Checkout · added" in view
    assert "+second" in view and "-first" in view and "hiddenvalue" not in view
    (repo/"sample").unlink()
    (repo/"sample").symlink_to(repo/"added")
    assert "1 skipped" in changes.compare(repo,set())
print("Verified peer attribution, escalation, operator resolution, duplicate refusal, diff scope, masking and symlinks")
