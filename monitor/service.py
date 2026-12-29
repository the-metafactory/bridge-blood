"""Per-user launchd jobs and local macOS presentation."""
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import time
import uuid

from collector import BINARY
from policy import daytime
from storage import ROOT, read, save

HERE = Path(__file__).resolve().parent
APP = ROOT/"Bridge Ivy.app"
LABEL = "org.metafactory.bridge-blood.monitor"
PLIST = Path.home()/"Library/LaunchAgents"/(LABEL+".plist")
DOMAIN = "gui/"+str(os.getuid())


def helper():
    contents = APP/"Contents"
    binary = contents/"MacOS/Ivy"
    binary.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["/usr/bin/swiftc","-module-cache-path",tmp,str(HERE/"Ivy.swift"),
                        "-o",binary], check=True)
    info = dict(CFBundleIdentifier="org.metafactory.bridge-blood.ivy", CFBundleExecutable="Ivy",
                CFBundleName="Bridge Ivy", CFBundlePackageType="APPL", CFBundleVersion="1",
                CFBundleShortVersionString="1.0", LSUIElement=True, BridgeBinary=str(BINARY))
    (contents/"Info.plist").write_bytes(plistlib.dumps(info))
    subprocess.run(["/usr/bin/codesign","--force","--sign","-",APP], check=True)
    subprocess.run(["/usr/bin/codesign","--verify","--strict",APP], check=True)


def agent(enable):
    target = DOMAIN+"/"+LABEL
    if PLIST.exists():
        old = plistlib.loads(PLIST.read_bytes())
        if old.get("Label") != LABEL:
            raise ValueError("Unexpected LaunchAgent")
        subprocess.run(["/bin/launchctl","bootout",target], stderr=subprocess.DEVNULL)
    if not enable:
        PLIST.unlink(missing_ok=True)
        return
    env = {k: os.environ[k] for k in ("PATH","XDG_STATE_HOME","BRIDGE_LAPTOP_REX","BRIDGE_LOCAL_ROLE",
                                      "SOMA_HOME") if k in os.environ}
    env["PATH"] = ":".join([str(Path.home()/d) for d in ("bin",".local/bin")] +
                           ["/opt/homebrew/bin","/usr/local/bin","/usr/bin","/bin","/usr/sbin","/sbin"])
    job = dict(Label=LABEL, ProgramArguments=["/usr/bin/python3","-I",str(HERE/"bridge.py"),"monitor","tick"],
               WorkingDirectory=str(BINARY.parent), RunAtLoad=True, StartInterval=15,
               EnvironmentVariables=env, ProcessType="Standard", LimitLoadToSessionType="Aqua")
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=PLIST.parent, delete=False) as stream:
        plistlib.dump(job,stream)
    os.replace(stream.name, PLIST)
    subprocess.run(["/bin/launchctl","bootstrap", DOMAIN, PLIST], check=True)


def native(urgent, brief):
    key = str(uuid.uuid4()).upper()
    result = ROOT/(key+".result")
    save("last-request.json", key)
    subprocess.run(["/usr/bin/open","-gn",APP,"--args",key,str(urgent),str(brief)], check=True, timeout=8)
    for _ in range(80):
        if result.exists():
            value = result.read_text()
            result.unlink()
            return value
        time.sleep(.15)
    return "permission or delivery unknown"


def late_receipt():
    # A user can take longer than the synchronous wait to answer the OS prompt.
    key = read("last-request.json", "")
    if not key:
        # Earlier requests may have been made before the service was updated.
        files = list(ROOT.glob("????????-????-????-????-????????????.result"))
        if len(files) != 1:
            return
        key = files[0].stem
    path = ROOT/(str(uuid.UUID(key)).upper()+".result")
    if path.exists():
        cache = read("presentation.json", {})
        cache["status"] = path.read_text()
        save("presentation.json",cache)
        path.unlink()


def present(snapshot, now):
    if not snapshot["notify"] or not daytime(now) or not 0 <= now-snapshot["sampled"] <= 150:
        return
    cache = read("presentation.json", {})
    if cache.get("status") == "permission denied" and now-cache.get("at",0) < 900:
        return
    prior = cache.get("sent", {})
    active = {row["ref"] for row in snapshot["rows"]}
    pending = set(snapshot["pending"]) - prior.keys()
    brief = set(snapshot["brief"]) - set(snapshot["pending"])
    if cache.get("slot") == snapshot["slot"]:
        brief.clear()
    if not (pending or brief):
        return
    # Reserve before calling macOS. An ambiguous result must never trigger a blind retry.
    cache.update(sent={ref:now for ref in (set(prior) & active) | pending},
                 slot=snapshot["slot"], status="delivery unknown", at=now)
    save("presentation.json", cache)
    result = native(len(pending), len(brief))
    if result in ("quiet hours", "permission denied", "delivery failed"):
        cache.update(sent=prior, slot="")
    cache["status"] = result
    save("presentation.json", cache)
