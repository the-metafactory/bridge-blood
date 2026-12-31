"""Isolated transcript, live-event and disconnect tests."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

base = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(base/"monitor"))
import insights

def event(kind, **fields):
    return dict(timestamp="2026-01-01T00:00:00.123Z",payload=dict(type=kind,**fields))

rows = [event("user_message",message="Fix flaky tests"),
        event("function_call",name="update_plan",arguments=json.dumps(dict(plan=[dict(step="Inspect",status="in_progress")]))),
        event("function_call",name="exec_command",call_id="x",arguments='{"cmd":"pytest"}'),
        event("function_call_output",call_id="x",output="2 passed, 1 failed\nProcess exited with code 1"),
        event("patch_apply_end",success=True,changes={"test.py":{}}),event("task_complete")]
summary, turns = insights.rollup(rows,"codex")
assert summary["activity"] == turns[0]["activity"] == "Turn finished · Fix flaky tests"
assert len(turns)==1 and summary["plan"] == "0/1 Inspect"
assert summary["changes"]=="test.py" and "2 passed, 1 failed" in summary["receipt"]
assert "1 reported errors" in summary["receipt"]
rows += [event("user_message",message="API_KEY=never-show"),event("task_complete")]
summary, turns = insights.rollup(rows,"codex")
assert "never-show" not in repr((summary,turns))
assert summary["objective"] == "Fix flaky tests" and "tests unknown" in summary["receipt"]
claude = [dict(type="user",message=dict(content="Check API")),
          dict(type="assistant",message=dict(content=[dict(type="tool_use",name="Task",input=dict(description="Inspect build"))],stop_reason="end_turn"))]
summary,_=insights.rollup(claude,"claude",True)
assert summary["agents"]=="Inspect build" and "Partial" in summary["coverage"]

for word in ("task-runner", "desk-ui", "disk-usage", "task-runner-with-long-name"):
    assert insights.clean(word) == word
assert "abcdef" not in insights.clean("key: sk-0123456789abcdef")
wrappers = [dict(type="user", message=dict(content=s)) for s in
            ("<command-name>/clear", "<command-message>/model", "<local-command-stdout>model",
             "[Request interrupted by user]")]
cwd = "/tmp/example-project/work/application"
edited = "long_project_name/subsystem/monitor/insights.py"
claude_edit = [
    dict(type="assistant", message=dict(content=[dict(type="tool_use", id="a", name="Edit",
        input=dict(file_path=cwd+"/"+edited))])),
    dict(type="user", message=dict(content=[dict(type="tool_result", tool_use_id="a", content="ok")]))]
summary, turns = insights.rollup(wrappers+claude[:1]+claude_edit+claude[1:], "claude", cwd=cwd)
assert len(turns) == 1 and summary["objective"] == "Check API"
assert summary["changes"] == edited and turns[0]["activity"] == "Turn finished · Check API"

with tempfile.TemporaryDirectory() as tmp:
    gap = Path(tmp)/"partial.jsonl"
    # A second request in the omitted middle owns every record in the tail.
    gap.write_text(json.dumps(rows[0])+"\n"+" "*1500000+"\n"+json.dumps(rows[-2])+"\n"+
                   " "*2600000+"\n"+"\n".join(map(json.dumps, rows[1:6])))
    sampled, partial = insights.records(gap)
    assert partial and None in sampled
    summary, turns = insights.rollup(sampled, "codex", partial)
    assert len(turns) == 1 and "receipt" not in summary and not summary["changes"] and not summary["plan"]
    assert not turns[0]["done"] and not turns[0]["tests"]
    summary, turns = insights.rollup(sampled + rows[:6], "codex", partial)
    assert len(turns) == 2 and turns[1]["done"] and "2 passed" in summary["receipt"]

    meta = event("session_meta", id="thread", cwd=cwd)
    with patch.object(insights, "resume_path", return_value=(gap, True, "thread")), \
         patch.object(insights, "records", return_value=([meta]+rows[:6], True)):
        os.utime(gap, (0, 0))
        result, events = insights.inspect(["codex","1",cwd,"block","session"])
        assert len(events) == 1 and events[0]["coverage"] == result["coverage"]
        assert all(flag in result["coverage"] for flag in ("inferred link", "Partial transcript", "stale"))

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    rex = root/"rex"
    rex.write_text("""#!/bin/sh
echo stream >> "$HOME/runs"
if [ ! -e "$HOME/first" ]; then touch "$HOME/first"; exit 1; fi
sleep .4
echo '{"type":"program_status_changed"}'
exec sleep 20
""")
    rex.chmod(0o700)
    env = dict(HOME=tmp,PATH=tmp+":/usr/bin:/bin",XDG_STATE_HOME=tmp)
    marker = root/"bridge-blood/monitor/change.json"
    with subprocess.Popen(["/usr/bin/python3","-I",base/"monitor/bridge.py","insights","watch"],env=env,stdin=subprocess.PIPE) as proc:
        try:
            values=set()
            for _ in range(120):
                if marker.exists():
                    values.add(marker.read_text())
                if len(values) >= 3:
                    break
                time.sleep(.1)
            assert len(values)>=3 and len((root/"runs").read_text().splitlines())>=2
            proc.stdin.close()
            assert proc.wait(timeout=2)==0
        finally:
            if proc.poll() is None:
                proc.kill()
print("Verified two transcript formats, masking, receipts, event refresh, reconnect and shutdown")
