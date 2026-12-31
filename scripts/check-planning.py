"""Run the real routine dispatcher with only a private fixture executable."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

base = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(base/"monitor"))


def command(*args):
    with contextlib.redirect_stdout(io.StringIO()) as stream:
        planning.main(list(args))
        return json.loads(stream.getvalue().splitlines()[-1])


def reject(*args):
    try:
        command(*args)
    except ValueError:
        return
    raise AssertionError(args)


def reserve(key):
    due = resume(key)["next"]
    with patch("subprocess.Popen") as start:
        planning.tick(due)
        assert start.call_count==1
    return due


def remove(key, allowed=False, confirm=True):
    answer = key if confirm else "no"
    with patch("sys.stdin.isatty",return_value=True), patch("io.StringIO",TTY), patch("builtins.input",return_value=answer):
        if allowed:
            assert command("remove",key)=={"removed":key}
            reject("show",key)
        else:
            reject("remove",key)
            assert command("show",key)["id"]==key


def resume(key):
    with patch("sys.stdin.isatty",return_value=True), patch("io.StringIO",TTY), patch("builtins.input",return_value=key):
        return command("resume",key)


class TTY(io.StringIO):
    def isatty(self):
        return True


if "--codex-flags" in sys.argv:
    import planning
    argv = planning.codex_command(os.devnull)
    probe = subprocess.run([*argv,"--help"],stdin=subprocess.DEVNULL,capture_output=True,timeout=10)
    assert probe.returncode == 0 and b"Usage: codex exec" in probe.stdout,probe.stderr
    invalid = "--bridge-unsupported-flag"
    control = subprocess.run([*argv,invalid,"--help"],stdin=subprocess.DEVNULL,capture_output=True,timeout=10)
    assert control.returncode and invalid.encode() in control.stderr
    print("Installed Codex parses the routine arguments offline and rejects an unknown flag")
    sys.exit(0)


with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp).resolve()
    os.environ.clear()
    os.environ.update(HOME=str(home),XDG_STATE_HOME=str(home/"state"),PATH="/usr/bin:/bin")
    import planning
    cli = [str(base/"bridge_blood"),"plan"]
    item = json.loads(subprocess.check_output([*cli,"add","demo","ava","Verify receipts"]))
    assert json.loads(subprocess.check_output([*cli,"show",item["id"]]))==item
    assert subprocess.run([*cli,"list"],env=dict(os.environ,BRIDGE_DEMO="1"),capture_output=True).returncode
    assert planning.CODEX==home/".local/bin/codex"
    planning.CODEX.parent.mkdir(parents=True)
    planning.CODEX.write_text("""#!/bin/sh
set -eu
case "$*" in
    *"--sandbox read-only"*"--ephemeral"*"--web-search disabled"*) ;;
    *) exit 15 ;;
esac
while [ "$1" != "--output-last-message" ]; do shift; done
echo "$(cat)" >> "$HOME/invocations"
echo "Verified sample project" > "$2"
""")
    planning.CODEX.chmod(0o700)
    first = command("add","checkout","alex","Check dependencies","--session","closed")
    second = command("add","mobile","sam","Verify build","--depends",first["id"])
    assert second["status"]=="blocked" and second["blockedBy"]==[first["id"]]
    reject("finish",second["id"],"premature")
    command("handoff",first["id"],"ivy","--session","new")
    updated = command("show",first["id"])
    assert updated["owner"]=="ivy" and updated["objective"]==first["objective"]
    assert updated["history"][0]["session"]=="closed" and updated["downstream"]==[second["id"]]
    assert "blocked by "+first["id"] in "\n".join(planning.summary(0))
    command("finish",first["id"],"Verified")
    assert command("show",second["id"])["status"]=="open"
    assert command("show",first["id"])["outcome"]=="Verified"
    remove(first["id"])
    remove(second["id"])
    command("finish",second["id"],"Complete")
    remove(first["id"])
    remove(second["id"],confirm=False)
    remove(second["id"],allowed=True)
    remove(first["id"],allowed=True)
    repo = home/"repo"
    repo.mkdir()
    for args in (["init"],["-c","user.name=Test","-c","user.email=test@example.com","commit","--allow-empty","-m","seed"]):
        subprocess.run(["/usr/bin/git",*args],cwd=repo,capture_output=True,check=True)
    with planning.transaction() as state:
        state["enabled"]=True
    reject("routine",str(repo),"1","too frequent")
    record = command("routine",str(repo),"5","Review the tests")
    key = record["id"]
    assert record["paused"] and not record["runs"]
    with patch("sys.stdin.isatty",return_value=False):
        reject("resume",key)
    due = resume(key)["next"]
    remove(key)
    processes = []
    start = subprocess.Popen
    def capture(*args,**kwargs):
        child = start(*args,**kwargs)
        processes.append(child)
        return child
    with patch("subprocess.Popen",side_effect=capture):
        planning.tick(due-1)
        assert not processes
        planning.tick(due)
        planning.tick(due)
    assert len(processes)==1 and processes[0].wait(timeout=8)==0
    result = command("show",key)
    assert result["runs"][0]["result"]=="Verified sample project" and result["next"]==due+300
    planning.worker(key,result["runs"][0]["id"])
    command("pause",key)
    planning.tick(due+300)
    assert command("show",key)["next"] is None
    assert (home/"invocations").read_text()=="Review the tests\n"
    due = resume(key)["next"]
    with patch("subprocess.Popen") as launch:
        planning.tick(due)
        planning.tick(due+200)
        assert launch.call_count==1
    interrupted = command("show",key)
    assert interrupted["paused"] and interrupted["runs"][-1]["status"]=="interrupted"
    due = reserve(key)
    command("pause",key)
    remove(key)
    planning.worker(key,command("show",key)["active"])
    assert command("show",key)["runs"][-1]["status"]=="cancelled"
    due = reserve(key)
    with planning.transaction() as state:
        state["paused"] = True
    planning.worker(key,command("show",key)["active"])
    assert command("show",key)["runs"][-1]["status"]=="cancelled"
    with planning.transaction() as state:
        state["paused"] = False
    due = reserve(key)
    with patch("planning.time.time",return_value=due+61):
        planning.worker(key,command("show",key)["active"])
    assert command("show",key)["runs"][-1]["status"]=="interrupted"
    due = reserve(key)
    repo.rename(home/"old")
    repo.mkdir()
    planning.worker(key,command("show",key)["active"])
    assert command("show",key)["runs"][-1]["status"]=="failed"
    assert (home/"invocations").read_text()=="Review the tests\n"
    assert "paused" in "\n".join(planning.summary(due))
    with patch("sys.stdin.isatty",return_value=False):
        reject("remove",key)
    remove(key,confirm=False)
    remove(key,allowed=True)
print("Verified handoff, dependencies, fixture scheduler, duplicate prevention, pause, interruption, checkout identity and removal")
