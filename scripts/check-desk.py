"""Ten distinct panes and threads. No live Rex connections or model calls."""
from pathlib import Path
import json
import fcntl
import struct
import termios
import os
import runpy
import subprocess
import tempfile

from pty_harness import REDRAW, open_terminal, read_frame, write_inbox_view

base = Path(__file__).resolve().parents[1]
fixtures = runpy.run_path(str(base/"scripts/check-delivery.py"))
prepare = fixtures["prepare"]


def identifier(index):
    return f"22222222-2222-4222-8222-{index:012d}"


def build(root):
    reading = fixtures["READING"]
    prefix, tail = reading.split("    let data:")
    prefix += "    let rows:Vec<Obs> = []\n"
    for i in range(10):
        prefix += f'''
    record.title = "Session {i}"
    record.id = "{identifier(i)}"
    record.pane.session = "session:{identifier(i)}"
    record.session_id = record.pane.session.clone()
    record.pane.block = "block:{identifier(i)}"
    record.pane.window = "window:{identifier(i)}"
    record.project = "Repo {i}"
    record.pending_questions = {"true" if i < 5 else "false"}
    record.state = {".Decision" if i < 5 else ".Working"}
    rows.push(record.clone())
'''
    assert tail.count("items:[record]") == 1
    assert fixtures["REX"].count("a = sys.argv[4:]") == 1
    assert fixtures["SERVER"].count('assert p["threadId"] == thread') == 1
    reading = prefix+"    let data:"+tail.replace("items:[record]", "items:rows")
    rex = fixtures["REX"].replace("a = sys.argv[4:]", """
a = sys.argv[4:]
if a and a[0] in ("session","new") and "inspect" not in a:
    with Path("actions").open("a") as log:
        print(json.dumps(a), file=log)
    print(json.dumps(dict(session_id="session:"+host)) if mode != "malformed" else "{}")
    sys.exit()
for arg in a:
    if arg.startswith("session:"):
        thread = arg[8:]
        sid,wid,bid = arg, "window:"+thread, "block:"+thread
        break
if a == ["session","inspect",sid,"--json"]:
    print(json.dumps(dict(session_id=sid,windows=[dict(window_id=wid,focused_block_id=bid)])))
    sys.exit()
""")
    server = fixtures["SERVER"].replace('assert p["threadId"] == thread',
        'thread = p["threadId"]\n        assert thread.startswith("22222222-")')
    prepare(root, False, reading, rex, server)
    (root/"monitor").mkdir(exist_ok=True)
    (root/"monitor/bridge.py").write_text(r"""
import sys, json
if sys.argv[1] == "briefing":
    assert sys.argv[2:] in (["--json"],["--json","100"])
    from pathlib import Path
    if Path("mode").read_text() == "fail-brief":
        sys.exit(1)
    if Path("mode").read_text() == "retry-brief":
        assert sys.argv[2:] == ["--json","100"]
    print(json.dumps(dict(text="Since prior visit · [1] Waiting",links=["missing","a"*32+".1"],since="100")))
    sys.exit()
if sys.argv[1:] == ["peer","held"]:
    print(json.dumps(dict(text="agent-1 to agent-2 · held · can continue")))
    sys.exit()
from pathlib import Path
assert sys.argv[1] == "insights"
args = sys.argv[3:]
if sys.argv[2] == "watch":
    with Path("watchers").open("a") as stream:
        print("watch", file=stream)
    sys.stdin.read()
elif sys.argv[2] == "session":
    name, pid, cwd, block, session = args
    assert block[6:] == session[8:] and pid == "11" and name == "codex"
    print(json.dumps(dict(coverage="Transcript ready", objective="Check delivery "+block[-1],
        activity="Running tests", plan="2/3 · Retry", agents="Reviewer ready",
        receipt="2m · 3 edits · 5 tests passed", resources="50% context")))
elif sys.argv[2] == "diff":
    name, pid, cwd, block, session = args
    assert block[6:] == session[8:] and pid == "11"
    print(json.dumps(dict(text="Working tree "+block[-1]+"\n+change\npassword=not-for-display")))
elif sys.argv[2] == "timeline":
    assert len(args) == 50
    events = []
    for i in range(0,len(args),5):
        name, pid, cwd, block, session = args[i:i+5]
        if block[-1] in "12":
            events.append(dict(block=block, session=session, pid=pid, at="12:0"+block[-1],
                project="Repo "+block[-1], activity="Saved turn "+block[-1],coverage="Partial transcript · inferred link · stale"))
    if Path("mode").read_text() == "unavailable":
        print(json.dumps(dict(events=[], unavailable=10)))
    else:
        print(json.dumps(dict(events=sorted(events,key=lambda e:e["at"],reverse=True), unavailable=1)))
""")


def exercise(root):
    env = dict(PATH=str(root), HOME=str(root), CODEX_HOME=str(root/".codex"),
               XDG_STATE_HOME=str(root/"state"), NO_COLOR="1")
    mode = root/"mode"
    mode.write_text("")
    attempts = root/"attempts"
    attempts.write_text("")
    actions = root/"actions"
    actions.write_text("")
    master, slave = open_terminal(27, 110)
    proc = subprocess.Popen([root/"bridge_blood"], env=env, cwd=root, stdin=slave, stdout=slave, stderr=slave)

    def frame(key, text):
        result = read_frame(master, "", key, REDRAW)
        if text not in result and "BRIDGE / DESK" in result:
            result = read_frame(master, text, "", REDRAW)
        assert text in result, (text, result)
        return result

    try:
        screen = frame("", "Needs you 5")
        assert "10 projects" in screen and "5 working" in screen
        assert "YOUR DECISION" in screen and "Enter reply" in screen
        assert "10 visible" in screen and "Q1: Continue?" in screen
        assert "Objective · Check delivery" in screen and "Activity · Running tests" in screen
        assert "Last turn · 2m" in screen and "Plan · 2/3" in screen and "Subagents · Reviewer ready" in screen
        frame("L", "RECENT CONVERSATION")
        frame("L", "Transcript ready")
        timeline = frame("A", "ACTIVITY · 2 turns")
        assert timeline.index("Saved turn 2") < timeline.index("Saved turn 1")
        assert "inferred partial stale" in timeline and "Transcripts unavailable · 1" in timeline
        mode.write_text("unavailable")
        outage = frame("r", "Transcripts unavailable · 10")
        assert "No recorded activity" not in outage
        mode.write_text("")
        frame("r", "Saved turn 2")
        frame("?", "Select turn")
        frame("?", "ACTIVITY")
        fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack("HHHH",10,36,0,0))
        narrow = frame("", "Saved turn 1")
        assert "Enter session" in narrow and "Esc back" in narrow
        frame("j", "Saved turn 1")
        fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack("HHHH",27,110,0,0))
        frame("", "ACTIVITY")
        frame("\r", "Objective · Check delivery 1")
        frame("B","Since prior visit")
        frame("r","Since prior visit")
        mode.write_text("fail-brief")
        frame("r","Briefing unavailable")
        mode.write_text("retry-brief")
        frame("r","Since prior visit")
        mode.write_text("")
        frame("1","Briefing item changed")
        frame("b","Objective · Check delivery 1")
        write_inbox_view(env, "Second decision", dict(page="tracking"))
        frame("B","Since prior visit")
        assert "Second decision" in frame("2","From briefing")
        frame("\r","Follow-up tracking")
        frame("b","Second decision")
        frame("b","Objective · Check delivery 1")
        diff = frame("d", "Working tree 1")
        assert "b desk" in diff and "+change" in diff and "not-for-display" not in diff
        frame("r", "Working tree 1")
        frame("\x1b", "Objective · Check delivery 1")
        frame("M", "agent-1 to agent-2")
        frame("b", "Objective · Check delivery 1")
        assert not attempts.read_text()
        mode.write_text("changed")
        frame("", "Q1: Changed?")
        mode.write_text("")
        screen = frame("", "Q1: Continue?")
        seen = set()
        for i in range(5):
            recipient = next(n for n in range(5) if f"Repo {n} · Session {n}" in screen)
            assert recipient not in seen
            seen.add(recipient)
            frame("\r","Reply >")
            if i == 0:
                frame("\t","Local suggestion")
                frame("\x15","Reply >")
            answer = f"Answer for {recipient}"
            frame(answer,answer)
            preview = frame("\r","QUEUE IN LOCAL CODEX?")
            assert identifier(recipient) in preview and answer in preview
            assert len(attempts.read_text().splitlines()) == i
            if i == 0:
                mode.write_text("changed")
                frame("\r","unsent")
                assert not attempts.read_text()
                mode.write_text("")
                frame("s","QUEUE IN LOCAL CODEX?")
            screen = frame("\r",f"Needs you {4-i}")
            sent = [json.loads(line) for line in attempts.read_text().splitlines()]
            assert len(sent) == i+1 and sent[-1]["threadId"] == identifier(recipient)
            assert sent[-1]["input"][0]["text"] == "Q1: "+answer
        assert "Enter details" in screen and "Enter reply" not in screen
        frame("?","Session desk")
        frame("?","DESK")
        frame("W","projects")
        frame("W","BRIDGE / DESK")
        assert (root/"watchers").read_text().splitlines() == ["watch","watch"]
        frame("N","New shell")
        frame("new-one","new-one")
        frame("\r","y confirm")
        frame("y","complete")
        frame("R","Rename session")
        frame("renamed","renamed")
        preview = frame("\r","y confirm")
        frame("y","complete")
        frame("X","EVERY")
        frame("CLOSE","CLOSE")
        frame("\r","y confirm")
        frame("\x1b","Cancelled")
        assert len(actions.read_text().splitlines()) == 2
        frame("X","EVERY")
        frame("CLOSE","CLOSE")
        frame("\r","y confirm")
        frame("y","complete")
        new, rename, close = map(json.loads,actions.read_text().splitlines())
        assert new == ["new","new-one","--json"]
        assert rename[:2] == ["session","rename"] and rename[2] in preview and rename[3] == "renamed"
        assert close == ["session","kill",rename[2]]
        mode.write_text("malformed")
        frame("N","New shell")
        frame("other","other")
        frame("\r","y confirm")
        frame("y","Creation uncertain")
        assert not (root/"unexpected").exists()
    finally:
        proc.kill()
        proc.wait()
        os.close(master)
        os.close(slave)


with tempfile.TemporaryDirectory(prefix="bridge-desk-") as tmp:
    root = Path(tmp).resolve()
    build(root)
    exercise(root)
    print("PASS · 10 panes, 5 exact replies, changed turn refused, live refresh and session actions")
