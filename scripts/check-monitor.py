"""Deterministic monitoring, privacy, PTY and receiver checks without notification delivery."""
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import uuid
from unittest.mock import patch

from supervision_checks import check_supervision
from pty_harness import open_terminal, read_frame, REDRAW

BASE = Path(__file__).resolve().parents[1]
BINARY = BASE/"bridge_blood"
sys.path.insert(0, str(BASE/"monitor"))


def stamp(value):
    return int(datetime.fromisoformat(value).replace(tzinfo=policy.ZONE).timestamp())


def fixture(now):
    row = dict(status="done", state="decision", question=True, checked=True, eligible=True,
               title="private-title", session="s1", id="p1", attempt="", pid=1, at=now*1000, notice=False)
    return dict(sources=[dict(host="Mini", source="rex", coverage="ready", rows=[row])],
                records=[], tracking=True)


def fresh_state(now):
    state = policy.initial()
    state.update(enabled=True, notify=True)
    sample = fixture(now)
    policy.reconcile(state,sample,now)
    return state, sample, sample["sources"][0]["rows"][0]


def quiet_hours():
    for day in ("2026-03-29","2026-10-25"):
        for clock, expected in (("07:59",False),("08:00",True),("17:59",True),("18:00",False)):
            assert policy.daytime(stamp(day+"T"+clock)) == expected
    now = stamp("2026-12-30T07:59")
    state, sample, _ = fresh_state(now)
    assert not policy.view(state,now)["notify"]
    policy.reconcile(state,sample,now+60)
    assert policy.view(state,now+60)["notify"]


def historical():
    now = stamp("2026-12-30T08:00")
    baseline = policy.initial()
    policy.reconcile(baseline, dict(sources=[],tracking=False,records=[]), now)
    old = fixture(now-100)
    old["sources"][0]["rows"][0].update(question=False,state="review")
    policy.reconcile(baseline,old,now+60)
    assert not policy.view(baseline,now+60)["rows"]


def dedup():
    now = stamp("2026-12-30T08:00")
    state, sample, row = fresh_state(now)
    for _ in range(100):
        policy.reconcile(state,sample,now)
    state["notify"] = False
    assert not policy.view(state,now)["notify"] and policy.view(state,now,True)["notify"]
    state["notify"] = True
    view = policy.view(state,now)
    ref, = view["pending"]
    assert view["brief"] == [ref]
    assert "private-title" not in json.dumps(policy.view(state,now,True))
    with patch.object(service,"native",return_value="accepted") as native:
        service.present(view,now)
        service.present(view,now)
        native.assert_called_once_with(1,0)
    row.update(question=False, checked=False)
    policy.reconcile(state,sample,now+60)
    assert not policy.view(state,now+60)["pending"]
    row.update(question=True,checked=True)
    policy.reconcile(state,sample,now+120)
    assert policy.view(state,now+120)["pending"] == [ref]


def snoozing():
    now = stamp("2026-12-30T08:00")
    state, sample, _ = fresh_state(now)
    ref, = policy.view(state,now)["pending"]
    snooze = dict(action="snooze",ref=ref,nonce=uuid.uuid4().hex)
    policy.apply(state,snooze,now+120)
    policy.apply(state,snooze,now+120)
    now += 3720
    policy.reconcile(state,sample,now-1)
    assert not policy.view(state,now-1)["pending"]
    policy.reconcile(state,sample,now)
    wake, = policy.view(state,now)["pending"]
    assert wake != ref


def reminders():
    now = stamp("2026-12-30T08:00")
    state, sample, row = fresh_state(now)
    for m in range(1,65):
        policy.reconcile(state,sample,now+60*m)
    now += 64*60
    reminder, = policy.view(state,now)["pending"]
    assert reminder.endswith(".2")
    policy.apply(state,dict(action="ack",ref=reminder,nonce=uuid.uuid4().hex),now)
    assert not policy.view(state,now)["pending"]
    row["at"] += 10000
    policy.reconcile(state,sample,now+1)
    assert len(policy.view(state,now+1)["pending"]) == 1
    row.update(question=False, checked=True)
    policy.reconcile(state,sample,now+2)
    assert not policy.view(state,now+2)["pending"]


def failures():
    now = stamp("2026-12-30T08:00")
    state, sample, row = fresh_state(now)
    row.update(status="error",state="decision",eligible=False,question=False)
    sample["records"].append(dict(id="review",kind="review",progress="failed",at=123))
    policy.reconcile(state,sample,now+3)
    assert len(policy.view(state,now+3)["pending"]) == 2
    policy.reconcile(state,dict(sources=[],tracking=False,records=[]),now+4)
    assert not policy.view(state,now+4)["pending"]
    assert policy.view(state,now+4)["rows"]


def closed_pane():
    now = stamp("2026-12-30T08:00")
    for kind, coverage, remains in (("question","ready",False),("question","partial",True),
                                    ("question","unavailable",True),("failure","ready",True)):
        state, sample, row = fresh_state(now)
        if kind == "failure":
            row.update(status="error",eligible=False,question=False)
            policy.reconcile(state,sample,now+1)
        source = sample["sources"][0]
        source.update(rows=[],coverage=coverage)
        policy.reconcile(state,sample,now+60)
        rows = [r for r in policy.view(state,now+60)["rows"] if r["kind"] == kind]
        assert bool(rows) == remains, (kind,coverage,rows)


def archive_unknown():
    now = stamp("2026-12-30T08:00")
    state, sample, row = fresh_state(now)
    def archive(at):
        ref, = [r["ref"] for r in policy.view(state,at)["rows"] if r["kind"] == "question"]
        policy.apply(state,dict(action="archive",ref=ref,nonce=uuid.uuid4().hex),at)
    try:
        archive(now)
        raise AssertionError("archived a confirmed question")
    except ValueError:
        pass
    sample["sources"][0].update(rows=[],coverage="partial")
    policy.reconcile(state,sample,now+60)
    archive(now+60)
    assert not [r for r in policy.view(state,now+60)["rows"] if r["kind"] == "question"]
    # The same question must alert again if its pane returns.
    sample["sources"][0].update(rows=[row],coverage="ready")
    policy.reconcile(state,sample,now+120)
    assert len(policy.view(state,now+120)["pending"]) == 1


def archived_failure_stays_archived():
    now = stamp("2026-12-30T08:00")
    state, sample, row = fresh_state(now)
    row.update(status="error",eligible=False,question=False)
    policy.reconcile(state,sample,now+1)
    source = sample["sources"][0]
    source.update(rows=[],coverage="partial")
    policy.reconcile(state,sample,now+60)
    ref, = [r["ref"] for r in policy.view(state,now+60)["rows"] if r["kind"] == "failure"]
    policy.apply(state,dict(action="archive",ref=ref,nonce=uuid.uuid4().hex),now+60)
    source.update(rows=[row],coverage="ready")
    policy.reconcile(state,sample,now+120)
    assert not [r for r in policy.view(state,now+120)["rows"] if r["kind"] == "failure"]


def briefing():
    now = stamp("2026-12-30T08:00")
    state, sample, _ = fresh_state(now)
    sample["records"].append(dict(id="review",kind="review",progress="active",report=True,at=123))
    evening = stamp("2026-12-30T17:30")
    policy.reconcile(state,sample,evening)
    assert policy.view(state,evening)["brief"]
    assert not policy.view(state,evening+151)["notify"]


def seed_ledger():
    import time
    now = int(time.time())
    device = uuid.uuid4().hex
    with storage.transaction() as state:
        state["enabled"] = True
        state["devices"][device] = 0
        policy.reconcile(state,fixture(now),now)
    return device, now


def failed_tick():
    _, now = seed_ledger()
    with patch.object(bridge.collector,"collect",side_effect=ValueError("missed")), patch.object(bridge.time,"time",return_value=now+60):
        bridge.tick()
    assert not storage.read("view.json",{})["fresh"]
    with storage.transaction() as state:
        assert state["sampled"]==now and state["failed"]
        policy.reconcile(state,fixture(now),now)


def routing():
    now = stamp("2026-12-30T08:00")
    state, sample, row = fresh_state(now)
    assert policy.view(state,now,True)["rows"][0]["link"] == {"page":"mini"}
    sample["sources"][0].update(role="laptop",host="Laptop",label="private-alias")
    row["id"] = "pane-id"
    policy.reconcile(state,sample,now+1)
    local = policy.view(state,now+1)
    remote = policy.view(state,now+1,True)
    assert local["rows"][0]["link"]["label"] == "private-alias"
    assert "private-alias" not in json.dumps(remote) and "private-title" not in json.dumps(remote)
    assert remote["rows"][0]["link"]["id"] == "pane-id"
    assert not {"host","laptop","label","attempt"}.intersection(remote["rows"][0]["link"])


def triage():
    now = stamp("2026-12-30T08:00")
    state, sample, row = fresh_state(now)
    source = sample["sources"][0]
    source.update(coverage="partial",message="Missing process")
    row.update(project="/private/scope")
    source["rows"].append(dict(row,id="other"))
    policy.reconcile(state,sample,now+1)
    rows = policy.view(state,now+1)["rows"]
    assert [r["lane"] for r in rows] == ["Blocker","Blocker","Coverage"]
    assert "1/2" in rows[0]["label"] and "2/2" in rows[1]["label"]
    assert not rows[-1]["actionable"] and "Missing process" in rows[-1]["label"]
    assert "/private/" not in json.dumps(policy.view(state,now+1,True))
    source["rows"].clear()
    policy.reconcile(state,sample,now+2)
    assert all(not r["actionable"] for r in policy.view(state,now+2)["rows"])
    state = policy.initial()
    state["enabled"] = True
    source.update(source="ranger",coverage="ready",rows=[row])
    row.update(id=json.dumps(["current","repo","node","old"]),attempt="old",status="failed",question=False)
    policy.reconcile(state,sample,now)
    row.update(id=json.dumps(["current","repo","node","new"]),attempt="new",status="running",state="working")
    policy.reconcile(state,sample,now+1)
    assert policy.view(state,now+1)["rows"][0]["lane"] == "History"
    row["at"] += 1000
    policy.reconcile(state,sample,now+2)
    assert not policy.view(state,now+2)["rows"]


def watch_disconnect():
    now = stamp("2026-12-30T08:00")
    sample = fixture(now)
    source = sample["sources"][0]
    source.update(server="server",inventoryComplete=True)
    row, = source["rows"]
    row.update(status="working",question=False,eligible=False,state="working",checked=False)
    state = policy.initial()
    state["enabled"] = True

    def disconnected(offset):
        policy.reconcile(state,sample,now+offset)
        view = policy.view(state,now+offset,True)
        assert "private-title" not in json.dumps(view) and not view["pending"]
        return [r["ref"] for r in view["rows"] if r["kind"]=="disconnected" and r["actionable"]]

    assert not disconnected(0)
    source.update(rows=[])
    assert not disconnected(60)
    source.update(inventoryComplete=False)
    assert not disconnected(120)
    source.update(inventoryComplete=True)
    assert not disconnected(180)
    policy.mark_failed(state)
    assert not disconnected(240)
    source.update(server="different")
    assert not disconnected(300)
    source.update(server="server")
    assert not disconnected(360)
    ref, = disconnected(420)
    assert disconnected(480) == [ref]
    source.update(rows=[row])
    assert not disconnected(540)
    row.update(session="other-session")
    assert not disconnected(600) and not disconnected(660)
    assert len(state["agents"]) == 1
    row.update(status="done",state="review",at=(now+720)*1000)
    assert not disconnected(720)
    source.update(rows=[])
    assert not disconnected(780) and not disconnected(840)


def waiting_and_stalls():
    now = stamp("2026-12-30T08:00")
    sample = fixture(now-1800)
    source = sample["sources"][0]
    source.update(source="ranger")
    row, = source["rows"]
    row.update(question=False,eligible=False,state="limited",status="running",active=True,attempt="id")
    assert not policy.source_flow(row,now-1)
    assert policy.source_flow(row,now) == "silent"
    row.update(state="waiting",status="blocked",active=False)
    assert not policy.source_flow(row,now)
    assert bridge.collector.source_health(source)["externalWait"] == 1
    row.update(status="failed")
    assert policy.source_flow(row,now) == "failure"


def recover_probes():
    now = stamp("2026-12-30T08:00")
    retry = fixture(now)
    source = retry["sources"][0]
    source.update(server="rex",inventoryComplete=True)
    row, = source["rows"]
    initial = dict(source, coverage="partial", rows=[dict(row,question=False,eligible=False,
                                                        status="",state="limited",checked=False)])
    assert bridge.collector.source_health(initial)["missingStatus"] == 1
    with patch.object(bridge.collector,"run",return_value=retry):
        ranger = dict(host="Mini",source="ranger",coverage="unavailable",rows=[])
        retry["sources"].append(dict(ranger,coverage="ready"))
        bridge.collector.retry_sources([initial,ranger])
        assert ranger["coverage"] == "ready"
        assert initial == source
        initial.update(rows=[dict(row,question=False,checked=False,at=row["at"]-1)])
        bridge.collector.retry_sources([initial])
        assert bridge.collector.source_health(initial)["unchecked"] == 1
        initial["rows"][0]["at"] = row["at"]
        bridge.collector.retry_sources([initial])
        assert initial["rows"][0]["question"]


def delivery_receipts():
    now = stamp("2026-12-30T08:00")
    state, _, _ = fresh_state(now)
    view = policy.view(state,now)
    storage.prepare()
    for receipt in ("accepted","delivered to Notification Center","permission denied"):
        storage.save("presentation.json", {})
        with patch.object(service,"native",return_value=receipt) as native:
            service.present(view,now)
            service.present(view,now+1)
            native.assert_called_once_with(1,0)
        cache = storage.read("presentation.json",{})
        assert cache["status"] == receipt
        assert cache.get("confirmed",0) == (now if receipt.startswith("delivered") else 0)
        assert bool(cache["sent"]) == (receipt != "permission denied")


def workspace_boundary():
    import workspace
    device, now = seed_ledger()
    server = str(uuid.uuid4())
    ref, = feed.serve(device,dict(action="pull"),now)["pending"]
    with patch.object(workspace,"terminal"), patch.object(os,"execv") as ssh:
        try:
            workspace.connect(ref)
            raise AssertionError("Expected missing workspace configuration")
        except SystemExit as error:
            assert error.code == 78
        ssh.assert_not_called()
    command = f"bridge-open {server} {ref}"
    with patch.object(workspace,"terminal"), patch.object(os,"execve") as launch, patch.object(os,"chdir"):
        for bad in ("",command+" extra", command+";true",command.replace(server,str(uuid.uuid4())),
                    command.replace(".1",".2")):
            with patch.dict(os.environ,SSH_ORIGINAL_COMMAND=bad):
                try:
                    workspace.accept(device,server,now)
                    raise AssertionError("Invalid request accepted")
                except ValueError:
                    pass
        launch.assert_not_called()
        with patch.dict(os.environ,SSH_ORIGINAL_COMMAND=command,BRIDGE_INSTANCE="injected"):
            workspace.accept(device,server,now)
            launch.assert_called_once()
            assert launch.call_args.args[1][1:] == ["remote-start",server,ref]
            assert "BRIDGE_INSTANCE" not in launch.call_args.args[2]
            for identity, at in ((uuid.uuid4().hex,now),(device,now+151)):
                try:
                    workspace.accept(identity,server,at)
                    raise AssertionError("Revoked or stale access")
                except ValueError:
                    pass


def exclusive_lock():
    with storage.lock("sample.lock"):
        try:
            with storage.lock("sample.lock",False):
                raise AssertionError("concurrent writer")
        except BlockingIOError:
            pass


def feed_boundary():
    device, now = seed_ledger()
    def run(*args):
        return subprocess.check_output([BINARY,*args],text=True,timeout=15,cwd="/tmp")
    data = json.loads(run("inbox","--json"))
    ref, = data["pending"]
    assert "private-title" in run("inbox")
    import health
    build = health.build()
    assert health.valid(build)
    feed.serve(device,dict(action="pull",build=build),now)
    assert "build match" in run("monitor","health")
    remote = feed.serve(device,dict(action="pull"),now)
    assert "build unknown" in run("monitor","health")
    state = {}
    for interval in [15,30,55,55]:
        health.update(state,[dict(source="rex",host="local",coverage="unavailable")],now)
        assert state["sampleInterval"] == interval
    health.update(state,[dict(source="rex",host="local",coverage="ready")],now)
    assert state["coverage"][0]["lastReady"] == now
    health.update(state,[dict(source="rex",host="local",role="laptop",coverage="unavailable")],now)
    assert state["coverage"][0]["lastReady"] == 0
    assert "private-title" not in json.dumps(remote) and remote["pending"] == [ref]
    forced = [BINARY,"monitor","feed",device]
    request = '{"protocol":1,"action":"pull"}\n'
    for command, body in [("true",request),("", "x"*1025+"\n"),("",'{"protocol":2,"action":"pull"}\n')]:
        assert subprocess.run(forced,input=body,text=True,env=dict(os.environ,SSH_ORIGINAL_COMMAND=command),
                              capture_output=True).returncode != 0
    result = subprocess.run(forced,input=request,capture_output=True,text=True,check=True)
    with patch.object(feed.subprocess,"run",return_value=result) as ssh:
        assert feed.exchange("mini.local",{"action":"pull"})["pending"] == [ref]
        argv = ssh.call_args.args[0]
        assert "-oStrictHostKeyChecking=yes" in argv and "-oIdentitiesOnly=yes" in argv
    with patch.object(feed.subprocess,"run",return_value=subprocess.CompletedProcess([],65)):
        try:
            feed.exchange("mini.local",{"action":"pull"})
            raise AssertionError("version mismatch accepted")
        except feed.VersionMismatch:
            pass
    for command in (["monitor","pause"], ["inbox","ack",ref]):
        assert subprocess.run([BINARY,*command],env=dict(os.environ,BRIDGE_INSTANCE="paired"),
                              capture_output=True).returncode != 0
    for req in [dict(action="launch"),dict(action="pull",extra="bad"),dict(action="ack")]:
        try:
            feed.serve(device,req,now)
            raise AssertionError("bad request")
        except ValueError:
            pass


def project_history():
    import time
    import timeline
    import priorities
    now = int(time.time())
    def run(*args):
        return subprocess.check_output([BINARY,"monitor",*args],text=True,timeout=10)
    run("track",str(BASE))
    run("depends","app","lib")
    run("depends","lib","core")
    assert subprocess.run([BINARY,"monitor","depends","core","app"],capture_output=True).returncode
    sample = fixture(now)
    row = sample["sources"][0]["rows"][0]
    row.update(project="core", question=False, status="failed")
    sample["records"].append(dict(id="review1",project="lib",kind="review",at=now*1000,
                                  progress="active", report=True))
    with storage.transaction() as state:
        state.update(enabled=True)
        policy.reconcile(state,sample,now)
    timeline.capture(sample,now)
    timeline.capture(sample,now)
    text = run("timeline")
    assert text.count("rex failure") == 1 and "git commit" in text and "review ready" in text
    assert "private-title" not in text and "git commit" not in run("timeline","--project","lib")
    row.update(at=(now+1)*1000)
    timeline.capture(sample,now+1)
    data = storage.read(timeline.FILE,{})
    edges = timeline.config()["edges"]
    plan = priorities.recommend(state,data,edges,"app",now+1)
    assert "required by app, lib" in plan[0] and "Compare failures" in plan[0], plan
    assert "stale" in priorities.recommend(state,data,edges,"app",now+999)[0]
    assert "core" in run("ivy","--project","app")
    run("undepend","lib","core")
    assert "core" not in run("ivy","--project","app")
    run("untrack",str(BASE))
    assert not timeline.config()["repos"]
    storage.save(timeline.FILE,dict(data,version=2))
    timeline.best_effort(timeline.capture,sample,now)
    assert storage.read(timeline.FILE,{})["version"] == 2
    storage.save("receiver.json",dict(enabled=True,notify=False))
    assert "on the Mini" in run("ivy")


def inbox_pty():
    device, now = seed_ledger()
    feed.inbox()
    master, slave = open_terminal(25,100)
    proc = subprocess.Popen([BINARY,"start"],cwd=BASE,stdin=slave,stdout=slave,stderr=slave)
    try:
        read_frame(master,"1 urgent · Unanswered question","",REDRAW)
        for key, title in [("H","health"),("T","timeline"),("I","ivy")]:
            read_frame(master,"BRIDGE / "+title,key,REDRAW)
            read_frame(master,"BRIDGE / "+title,"r",REDRAW)
            read_frame(master,"1 urgent · Unanswered question","b",REDRAW)
        read_frame(master,"BRIDGE / INBOX","i",REDRAW)
        read_frame(master,"To act","t",REDRAW)
        read_frame(master,"Saved · ack","a",REDRAW)
        read_frame(master,"acknowledged","t",REDRAW)
        assert "inbox ack question" in subprocess.check_output([BINARY,"monitor","timeline"],text=True)
        assert not feed.serve(device,dict(action="pull"),now+1)["pending"]
        read_frame(master,"","q",b"\x1b[?1049l")
        assert proc.wait(timeout=5)==0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        os.close(master)
        os.close(slave)


def revocation():
    device, now = seed_ledger()
    with storage.transaction() as state:
        del state["devices"][device]
    try:
        feed.serve(device,dict(action="pull"),now)
        raise AssertionError("revoked key")
    except ValueError:
        pass


def corruption():
    seed_ledger()
    ledger = storage.ROOT/"ledger.json"
    assert ledger.stat().st_mode & 0o777 == 0o600
    ledger.write_text("{}")
    assert subprocess.run([BINARY,"inbox"],capture_output=True).returncode != 0
    assert ledger.read_text()=="{}"


with tempfile.TemporaryDirectory() as folder:
    os.environ.update(XDG_STATE_HOME=folder,HOME=folder,PATH="/usr/bin:/bin",BRIDGE_DEMO="0")
    for k in ("BRIDGE_INSTANCE","BRIDGE_LAPTOP_REX","SOMA_HOME","BRIDGE_EXPECT_PAIR"):
        os.environ.pop(k,None)
    import policy, storage, service, feed, bridge
    check_supervision(policy,fixture,stamp)
    storage.prepare()
    for check in (quiet_hours,historical,dedup,snoozing,reminders,failures,closed_pane,archive_unknown,archived_failure_stays_archived,briefing,routing,triage,watch_disconnect,waiting_and_stalls,recover_probes):
        check()
    for check in (failed_tick,delivery_receipts,workspace_boundary,exclusive_lock,feed_boundary,inbox_pty,project_history,revocation,corruption):
        base = Path(folder)/check.__name__
        with patch.dict(os.environ, XDG_STATE_HOME=str(base)), patch.object(storage,"BASE",base), \
                patch.object(storage,"ROOT",base/"bridge-blood/monitor"):
            check()
    subprocess.run([sys.executable,"-B",BASE/"scripts/check-daily.py"],check=True,timeout=60)
    print("PASS · Zurich gates, dedup, snooze, reminder, failure, digest, receiver, PTY, locks, corruption")
