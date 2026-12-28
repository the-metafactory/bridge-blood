"""Exercise the operator terminal in a temporary home. Optional real Ranger CLI."""
import argparse
import json
import os
from pathlib import Path
import pty
import select
import shutil
import sqlite3
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
KEY = "acme/tool#1"
parser = argparse.ArgumentParser()
parser.add_argument("--ranger", type=Path, help="Ranger checkout with Bun dependencies")
args = parser.parse_args()

with tempfile.TemporaryDirectory(prefix="bridge-drain-") as tmp:
    home = Path(tmp).resolve()
    db = home / "test.sqlite"
    config = home / ".config/ranger/ranger.yaml"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps(dict(
        version=1, maps=[dict(repo="acme/tool", root=1, walk="full",
        commands=dict(test="bun test"), discord=dict(tokenEnv="TEST_DISCORD", channelId="1234567890"))],
        bot=dict(identity="ivy-bot"), auth=dict(defaultWriteTokenEnv="TEST_WRITE"),
        state=dict(journalPath=str(db)), workers=dict(spawnCapPerDay=10))))
    ranger = home / ".local/bin/ranger"
    ranger.parent.mkdir(parents=True)
    dashboard = home / "dashboard"
    dashboard.write_text(f"#!{sys.executable}\n" + r'''
import datetime, json, sqlite3
from pathlib import Path
drained = Path("gate").exists()
if Path("test.sqlite").exists():
    with sqlite3.connect("test.sqlite") as db:
        drained = db.execute("select value from health where key='drain.map.acme/tool#1'").fetchone() == ("true",)
if Path("flip").exists():
    drained = not drained
now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z")
if Path("cached").exists():
    now = (datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(seconds=30)).isoformat(timespec="milliseconds").replace("+00:00","Z")
print(json.dumps(dict(generatedAt=now, refreshing=False, refreshError=None,
    maps=[dict(key="acme/tool#1",ok=True, servedOnly=False,lane="headless",walk="full")],
    gates=dict(drainedMaps=["acme/tool#1"] if drained else [])))+"200",end="")
''')
    dashboard.chmod(0o700)
    ranger.write_text(f"#!{sys.executable}\n" + r'''
import os, sys, json
from pathlib import Path
args = sys.argv[1:]
off = "--off" in args
assert args == ["drain","--map","acme/tool#1"] + (["--off"] if off else []) + ["--config",str(Path.cwd()/".config/ranger/ranger.yaml")]
with open("calls","a") as f:
    f.write("call\n")
if Path("uncertain").exists():
    Path("gate").touch()
    print("unconfirmed")
    sys.exit(0)
if Path("wrong").exists():
    print(json.dumps(dict(scope="map",key="acme/tool#1",was=False,drained=True)))
    sys.exit(0)
if "TEST_CLI" in os.environ:
    os.dup2(os.open("ranger.err",os.O_CREAT|os.O_WRONLY,0o600),2)
    os.execv(os.environ["TEST_BUN"],["bun",os.environ["TEST_CLI"],*args])
gate = Path("gate")
was = gate.exists()
if off:
    gate.unlink()
else:
    gate.touch()
print(json.dumps(dict(scope="map",key="acme/tool#1",was=was,drained=not off)))
''')
    ranger.chmod(0o700)
    for src in ROOT.glob("*.blood"):
        text = src.read_text()
        if src.name == "sources.blood":
            assert '"/usr/bin/curl"' in text
            text = text.replace('"/usr/bin/curl"',json.dumps(str(dashboard)))
        (home / src.name).write_text(text)
    exe = home / "probe"
    subprocess.run(["blood","build","-o",str(exe)],cwd=home,check=True)
    env = dict(HOME=str(home), PATH=os.environ["PATH"])
    if args.ranger:
        env.update(TEST_CLI=str(args.ranger.resolve()/"src/cli.ts"), TEST_BUN=shutil.which("bun"))
    def run(flag, reply, code, expected, change=None):
        master, slave = pty.openpty()
        proc = subprocess.Popen([exe,"drain",flag,KEY],stdin=slave,stdout=slave,stderr=slave,cwd=home,env=env)
        os.close(slave)
        data = b""
        try:
            while select.select([master],[],[],20)[0]:
                try:
                    block = os.read(master,4096)
                except OSError:
                    break
                if not block:
                    break
                data += block
                if reply is not None and b"to cancel:" in data:
                    if change:
                        change()
                    os.write(master,(reply+"\n").encode())
                    reply = None
            assert proc.wait(timeout=2) == code and expected.encode() in data, (data, (home/"ranger.err").read_text() if (home/"ranger.err").exists() else "")
        finally:
            os.close(master)
            if proc.poll() is None:
                proc.kill()
                proc.wait()

    calls = home/"calls"
    run("--apply","",1,"Cancelled")
    run("--apply","undrain",1,"Cancelled")
    run("--apply","drain",1,"state changed",lambda: (home/"flip").touch())
    (home/"flip").unlink()
    run("--apply","drain",1,"state changed",lambda: config.write_text(config.read_text()+"\n"))
    run("--apply","drain",1,"state changed",lambda: (home/"cached").touch())
    (home/"cached").unlink()
    assert not calls.exists()
    for case in ("uncertain","wrong"):
        (home/case).touch()
        run("--apply","drain",1,"Observed gate: drained" if case == "uncertain" else "Observed gate: open")
        (home/"gate").unlink(missing_ok=True)
        (home/case).unlink()
    run("--apply","drain",0,"is drained")
    run("--apply",None,0,"already")
    run("--off","undrain",0,"is open")
    run("--off",None,0,"already")
    assert calls.read_text().splitlines() == ["call"]*4
    if args.ranger:
        with sqlite3.connect(db) as conn:
            assert conn.execute("select value from health where key='drain.map.acme/tool#1'").fetchone() == ("false",)
    print("PASS · approval, cancellation, changed scope, uncertain receipts, independent gate, no replay")
