"""Clock-controlled monitor checks. No polling, worker commands or live notifications."""
import json
import uuid


def check_supervision(policy, fixture, stamp):
    now = stamp("2026-12-30T20:00")
    sample = fixture(now-1800)
    state = policy.initial()
    state["enabled"] = state["notify"] = True
    row, = sample["sources"][0]["rows"]
    row.update(status="working",state="working",question=False,eligible=False,checked=False)

    def observe(offset):
        policy.reconcile(state,sample,now+offset)
        result = policy.view(state,now+offset,True)
        assert "private-title" not in json.dumps(result)
        return result

    first, = observe(0)["rows"]
    assert not first["followUp"]
    assert not policy.view(state,now+60)["rows"][0]["followUp"]  # elapsed time alone
    view = observe(60)
    promoted, = view["rows"]
    assert promoted["followUp"] and promoted["lane"] == "Follow up"
    assert "Still quiet" in promoted["label"] and "Inspect activity" in promoted["next"]
    assert first["ref"] == promoted["ref"] and not view["pending"] and not view["notify"]
    assert not policy.view(state,now+220)["rows"][0]["followUp"]
    policy.mark_failed(state)
    assert not observe(120)["rows"][0]["followUp"]
    assert observe(180)["rows"][0]["followUp"]
    assert not observe(420)["rows"][0]["followUp"]
    ref = observe(480)["rows"][0]["ref"]
    policy.apply(state,dict(action="snooze",ref=ref,nonce=uuid.uuid4().hex),now+480)
    assert not observe(540)["rows"][0]["followUp"]
    assert not observe(4080)["rows"][0]["followUp"]
    revived, = observe(4140)["rows"]
    assert revived["followUp"]
    policy.apply(state,dict(action="ack",ref=revived["ref"],nonce=uuid.uuid4().hex),now+4140)
    assert not observe(4200)["rows"][0]["followUp"]
    row.update(at=(now+4260)*1000)
    assert not observe(4260)["rows"]

    sample = fixture(now)
    state = policy.initial()
    state["enabled"] = True
    observe(0)
    day = 86400
    assert not observe(day)["rows"][0]["followUp"]
    question, = observe(day+60)["rows"]
    assert question["lane"] == "Blocker" and question["followUp"] and question["urgent"]
    assert "answer" in question["next"] and "24h" in question["label"]
    sample["sources"][0].update(rows=[],coverage="unavailable")
    assert not any(r["followUp"] for r in observe(day+120)["rows"])

    sample = dict(sources=[],tracking=True,records=[
        dict(kind="review",id="record",at=now*1000,progress="active",report=False)])
    assert not observe(day+180)["rows"][0]["followUp"]
    assert observe(day+240)["rows"][0]["followUp"]
    sample["tracking"] = False
    assert not any(r["followUp"] for r in observe(day+300)["rows"])
    sample["tracking"] = True
    sample["records"][0]["report"] = True
    assert not any(r["followUp"] for r in observe(day+360)["rows"])
    print("PASS · repeated evidence, stale reset, forgotten decisions, report verification and suppression")
