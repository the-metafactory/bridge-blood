"""Read Ivy's briefing through the local executable, with isolated state."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

base = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(base/"monitor"))
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(HOME=tmp,XDG_STATE_HOME=tmp)
    import briefing, policy, recovery, storage, timeline
    now=int(time.time())
    row=dict(status="done",state="decision",question=True,checked=True,eligible=True,
             title="Decision",session="s1",id="p1",attempt="",pid=1,at=now*1000,notice=False,project="A")
    sample=dict(sources=[dict(host="Mini",source="rex",coverage="ready",rows=[row])],records=[],tracking=True)
    with storage.transaction(now) as state:
        state.update(enabled=True)
        policy.reconcile(state,sample,now)
    before=storage.read("ledger.json",{})
    timeline.append([("earlier","Old","rex","finished",1)],now-300)
    timeline.append([("issue","A","rex","failure",2),("tests","B","rex","finished",3),
                     ("lost","C","rex","disconnected",4),("reply","A","reply","uncertain",5)],now-10,["missing"])
    storage.save("last-visit.json",now-100)
    def visit():
        return json.loads(subprocess.check_output([base/"bridge_blood","briefing","--json"]))
    result=visit()
    text=result["text"]
    assert "[1]" in text and result["links"] == [storage.read("view.json",{})["rows"][0]["ref"]]
    assert "A · rex failure" in text and "B · rex finished" in text and "Old" not in text
    assert "Disconnected" in text and "reconcile" in text and "unavailable" in text
    assert "No changes recorded" in visit()["text"]
    assert before==storage.read("ledger.json",{})
    r=[dict(payload=dict(type="turn_aborted"))]
    assert "Interrupted" in recovery.resources(r,{},now)
    r.append(dict(payload=dict(type="task_started")))
    r.append(dict(payload=dict(type="token_count",rate_limits=dict(primary=dict(used_percent=100,resets_at=now+10)))))
    status=recovery.resources(r,dict(resources="92% used",context_percent=92),now)
    assert "Interrupted" not in status and "resets" in status and "High context" in status
    assert not recovery.resources(r,{},now+12)
    assert "Monitoring gap" in briefing.report(now,now,policy.initial(),dict(events=[]),[],0)["text"]
print("Verified briefing cursor, two projects, linked alerts, recovery, reset time, coverage and unchanged ledger")
