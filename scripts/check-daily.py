"""Exercise the Zurich schedule, redaction and both read-only surfaces."""
from datetime import datetime
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from pty_harness import REDRAW, open_terminal, read_frame

BASE = Path(__file__).resolve().parents[1]
BINARY = BASE/"bridge_blood"
sys.path.insert(0, str(BASE/"monitor"))


def stamp(value):
    return int(datetime.fromisoformat(value).replace(tzinfo=policy.ZONE).timestamp())


def schedule(day):
    morning = stamp(day+"T08:00")
    evening = stamp(day+"T17:30")
    state = policy.initial()
    state["enabled"] = True
    row = dict(status="done", state="decision", question=True, checked=True, eligible=True,
               title="private-title", session="s1", id="p1", attempt="", pid=1, at=(morning-60)*1000,
               notice=False, project="/secret/one")
    rows = [row,dict(row,id="p2",status="failed",question=False,project="/secret/two"),
            dict(row,id="p3",status="working",state="working",question=False,project="/secret/three")]
    sample = dict(sources=[dict(host="private-host",source="rex",coverage="ready",rows=rows)],
                  records=[],tracking=True)
    policy.reconcile(state,sample,morning-60)
    assert not policy.view(state,morning-60)["daily"]
    policy.reconcile(state,sample,morning)
    plan = policy.view(state,morning)["daily"]
    text = "\n".join(plan)
    assert "Morning plan" in text and day+" 08:00" in text
    assert text.index("Inspect the turn") < text.index("Check evidence")
    assert "pending decisions 1" in text and "working 1" in text and "/secret/three" in text
    remote = policy.view(state,morning,True)
    assert remote["dailyUntil"] == evening
    assert "since "+("28 Mar" if day.endswith("03-29") else "24 Oct")+" 17:30" in text
    assert "Project 1" in str(remote["daily"]) and "private-" not in str(remote) and "/secret/" not in str(remote)
    row.update(question=False,at=(morning+60)*1000,state="review")
    policy.reconcile(state,sample,morning+60)
    assert policy.view(state,morning+60)["daily"] == plan
    policy.reconcile(state,sample,evening)
    summary = policy.view(state,evening)["daily"]
    assert policy.view(state,evening)["dailyUntil"] == morning+86400
    assert "Evening summary" in summary[0] and "17:30" in summary[0]
    assert "completion notices 1" in str(summary) and "Inspect the turn" not in str(summary)
    assert not policy.view(state,evening+1800)["notify"]
    assert policy.view(state,evening+1800)["daily"] == summary
    return remote


def disconnected_priority():
    import daily
    now = stamp("2026-07-01T08:00")
    incident = dict(kind="disconnected",known=True,open=True,ack=False,until=0,id="f"*32,
                    opened=now,title="private-title",link=dict(project="/secret"))
    report = daily.build(dict(incidents={"id":incident}),dict(sources=[]),policy.local(now),policy.digest_window(policy.local(now)),
                         clean=policy.clean,unmuted=policy.unmuted,guidance=policy.guidance)
    assert "Check Rex coverage" in str(report["receiver"])
    assert "private-title" not in str(report["receiver"]) and "/secret" not in str(report["receiver"])


def surfaces(remote):
    storage.prepare()
    def command(*args):
        return subprocess.check_output([BINARY,"inbox","--daily",*args],text=True,timeout=12)
    assert "No scheduled" in command()
    storage.publish(remote,int(time.time())-160)
    assert "Cached" in command() and "Morning plan" in command()
    storage.publish(dict(remote,dailyUntil=int(time.time())-1),int(time.time()))
    before = (storage.ROOT/"view.json").read_bytes()
    assert "Previous briefing" in command()
    assert "Project 1" in command() and "Cached" not in command()
    assert subprocess.run([BINARY,"inbox","--daily","ack",remote["pending"][0]],capture_output=True).returncode
    master,slave = open_terminal(30,120)
    proc = subprocess.Popen([BINARY,"start"],stdin=slave,stdout=slave,stderr=slave)
    try:
        read_frame(master,"BRIDGE","",REDRAW)
        read_frame(master,"B daily","i",REDRAW)
        result = read_frame(master,"Morning plan","B",REDRAW)
        assert "private-title" not in result and "Project 1" in result
        read_frame(master,"BRIDGE / INBOX","b",REDRAW)
        read_frame(master,"","q",b"\x1b[?1049l")
        assert proc.wait(timeout=5)==0
        assert before == (storage.ROOT/"view.json").read_bytes()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        os.close(master)
        os.close(slave)


with tempfile.TemporaryDirectory() as folder:
    os.environ.update(XDG_STATE_HOME=folder,HOME=folder,PATH="/usr/bin:/bin",BRIDGE_DEMO="0",SOMA_HOME=folder)
    for key in ("BRIDGE_INSTANCE","BRIDGE_LAPTOP_REX","BRIDGE_EXPECT_PAIR"):
        os.environ.pop(key,None)
    import policy,storage
    disconnected_priority()
    schedule("2026-03-29")
    surfaces(schedule("2026-10-25"))
    print("PASS · morning, evening, DST, project activity, privacy, cache, CLI and terminal")
