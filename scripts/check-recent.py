"""Use an isolated Blood entry point and fake Rex. No live dashboard or pane access."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]

# Exercise the same input handler, rendering and reply functions as the TUI,
# without invoking the live Ranger or Soma providers.
PROBE = r'''
namespace bridge_blood

pub fn main() -> u8 {
    provide { std.sys.Host, std.os.Libc } {
        let w = workspace(false)
        replace_data(mut w, rex_readings("Fixture", Pair {}, ""))
        if w.rows.len() != 1 { return 1 }
        let _ = terminal_keys(mut w, "\r")
        let scenario = std.os.env("CASE") ?? ""
        let questions = scenario.starts_with("questions")
        let expected = scenario == "agent" || questions
        if scenario == "questions" {
            let _ = terminal_keys(mut w,"C")
            if !w.conversation || !screen(w,120,40,false).contains("fixture-secret") { return 13 }
            let _ = terminal_keys(mut w,"]")
            if w.question != 1 { return 14 }
            let _ = terminal_keys(mut w,"b")
        }
        if questions {
            if !open_questions(mut w).is_empty() { return 6 }
            if scenario == "questions-compacted" {
                if w.composer.questions != ["Q30: Should I update those items? I recommend yes. The fixture-secret checks passed."] { return 11 }
                let packet = draft_packet(w.composer)
                if packet.contains("private") || packet.contains("update them") || !packet.contains("Q30:") { return 12 }
            } else if scenario == "questions-single" {
                if w.composer.questions != ["Shall I file an issue for fixture-secret?"] { return 10 }
            } else if w.composer.questions != ["Q28: Should I publish? Check fixture-secret.", "Q29: Should I test?"] { return 7 }
            w.pin = "other"
            if fresh_composer(w) { return 8 }
            w.pin = ""
            if fresh_composer(w) != (scenario == "questions" || scenario == "questions-single" || scenario == "questions-compacted") || w.composer.approved { return 9 }
            w.composer = Composer {}
        }
        if screen(w, 120, 40, false).contains("fixture-secret") != expected { return 2 }
        for query in ["status", "selected", "inspect", "sleep"] {
            let json = reply(w, [query.clone()])
            if !valid_document(json) || json.contains("fixture-secret") { return 3 }
        }
        for flag in ["--all", "--brief"] {
            if reply(w, ["status", flag.clone()]).contains("fixture-secret") { return 4 }
        }
        let _ = terminal_keys(mut w, "ebpb")
        if w.page != .List || !w.recent.is_empty() || !w.recent_key.is_empty() { return 5 }
        0
    }
}
'''

FAKE = r'''
import json, os, sys
from pathlib import Path
a = sys.argv[1:]
assert a[:3] == ["--autostart=false", "--timeout", "1s"]
a = a[3:]
case = os.environ["CASE"]
questions = case.startswith("questions")
at = "2026-01-01T00:00:00Z"
host = "11111111-1111-4111-8111-111111111111"
sid, wid, bid = "session:"+host, "window:"+host, "block:"+host
pane = dict(host_id=host, block_id=bid, window_id=wid,
            creator_name="com.superlogical.terminal", placement="placed")
owner = dict(name="bash" if case == "shell" else "codex", pid=11)
if a == ["whoami", "--json"]:
    out = dict(host_id=host, endpoint="unix:///fixture")
elif a == ["ls", "--json"]:
    out = dict(sessions=[dict(session_id=sid, label="Trial")])
elif a == ["block", "ls", "-s", sid, "--json"]:
    out = dict(blocks=[pane])
elif a == ["block", "inspect", "-s", sid, "-w", wid, bid, "--json"]:
    Path("inspected").touch()
    out = dict(session_id=sid, block=pane)
elif a[:6] == ["block", "call", "-s", sid, "-b", bid]:
    if case == "changed" and Path("inspected").exists():
        owner["pid"] = 12
    out = {"program_status":dict(records=[dict(owner=owner,state="done" if questions else "working",
        title="Demo",updated_at=at)]),
        "process":dict(foreground=owner)}[a[6]]
elif a[:5] == ["api", "call", "-s", sid, "client.action"]:
    assert questions and json.loads(a[5]) == dict(action="bridge_detect", block_id=bid,
        args=dict(host=host, window=wid, pid=11, name="codex", at=at))
    out = dict(result=dict(pending=True))
elif a[:4] == ["do", "-s", sid, "-e"]:
    with open("captured", "a") as log:
        log.write("called\n")
    assert (questions or case == "agent") and Path("inspected").exists()
    assert a[5:9] == ["sid="+sid,"bid="+bid,"pid=11","name=codex"]
    fresh = len(a) > 10
    assert a[9:] == (["at="+at,"host="+host,"window="+wid] if fresh else []) + ["--json"]
    assert 'read("format"' in a[4] and 'read("process")' in a[4]
    out = dict(session=sid,block=bid,pid=11,text="fixture-secret")
    if questions:
        out["text"] = "⏺ Questions for you\n- Q28: Should I publish? Check fixture-secret.\n- Q29: Should I test?\n────────\n❯ Suggested text"
        if case == "questions-compacted":
            chrome = "" if fresh else (
                "  ⎿  Referenced file private/path\n"*5 + "  ⎿  Skills restored (private-skill)\n\n"
                '∷ Compacted while idle, before the prompt cache expired · turn off with "idleCompaction": false in settings.json\n\n')
            out["text"] = ("⏺ Done.\n  Q30: Should I update those items? I recommend yes. The fixture-secret checks passed.\n"
                           f"{chrome}────────\n❯ yes, update them\n────────\n○ status\n⏵⏵ auto mode on")
        if case == "questions-single":
            count = "121k" if fresh else "119.2k"
            rule = "─" * 194
            out["text"] = ("⏺ Previous report.…\n⏺ No new findings.\n  Shall I file an issue for fixture-secret?\n"
                           f"   new task? /clear to save {count} tokens\n{rule}\n❯ yes, file it\n{rule}\n○ status")
        if fresh:
            out["text"] += "\n────────\ncontext 80%"
            assert 'action="bridge_detect"' in a[4] and a[4].count("not same_turn()") == 2
            out["at"] = "2026-01-01T00:00:01Z" if case == "questions-turn" else at
            if case == "questions-context":
                out["text"] = out["text"].replace("Check", "Ignore")
else:
    raise RuntimeError("unexpected command")
print(json.dumps(out))
'''

with tempfile.TemporaryDirectory(prefix="bridge-recent-") as scratch:
    tmp = Path(scratch)
    for source in ROOT.glob("*.blood"):
        shutil.copyfile(source, tmp / source.name)
    (tmp / "main.blood").write_text(PROBE)
    binary = tmp / "probe"
    subprocess.run(["blood", "build", "-o", binary],
                   cwd=tmp, timeout=60, check=True)
    rex = tmp / "rex"
    rex.write_text("#!" + sys.executable + "\n" + FAKE)
    rex.chmod(0o700)
    for case in ("agent", "changed", "shell", "self", "questions", "questions-context", "questions-turn", "questions-single", "questions-compacted"):
        folder = tmp / case
        folder.mkdir()
        env = dict(PATH=scratch, HOME=scratch, CASE=case)
        if case == "self":
            env["REX_BLOCK"] = "block:11111111-1111-4111-8111-111111111111"
        subprocess.run([binary], cwd=folder, env=env, timeout=10, check=True)
        marker = folder / "captured"
        assert marker.exists() == (case == "agent" or case.startswith("questions"))
        if marker.exists():
            assert marker.read_text() == "called\n" * (4 if case == "questions" else 2 if case.startswith("questions") else 1)
print("PASS · verified agent, exact turn and context, local excerpt, no JSON exposure, back clears it")
