"""Isolated transcript, live-event and disconnect tests."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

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
