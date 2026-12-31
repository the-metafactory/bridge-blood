"""Clock-controlled monitor checks. No polling, worker commands or live notifications."""
import json
import uuid


def observe(policy, state, sample, at):
    policy.reconcile(state, sample, at)
    result = policy.view(state, at, True)
    assert "private-title" not in json.dumps(result)
    return result


def silent_worker(policy, fixture, now):
    sample = fixture(now-1800)
    state = dict(policy.initial(), enabled=True, notify=True)
    row, = sample["sources"][0]["rows"]
    row.update(status="working", state="working", question=False, eligible=False, checked=False)

    def tick(offset):
        return observe(policy, state, sample, now+offset)

    first, = tick(0)["rows"]
    assert not first["followUp"]
    assert not policy.view(state, now+60)["rows"][0]["followUp"]  # elapsed time alone
    view = tick(60)
    promoted, = view["rows"]
    assert promoted["followUp"] and promoted["lane"] == "Follow up"
    assert "Still quiet" in promoted["label"] and "Inspect activity" in promoted["next"]
    assert first["ref"] == promoted["ref"] and not view["pending"] and not view["notify"]
    assert not policy.view(state, now+220)["rows"][0]["followUp"]
    policy.mark_failed(state)
    assert not tick(120)["rows"][0]["followUp"]
    assert tick(180)["rows"][0]["followUp"]
    assert not tick(420)["rows"][0]["followUp"]
    ref = tick(480)["rows"][0]["ref"]
    policy.apply(state, dict(action="snooze", ref=ref, nonce=uuid.uuid4().hex), now+480)
    assert not tick(540)["rows"][0]["followUp"]
    assert not tick(4080)["rows"][0]["followUp"]
    revived, = tick(4140)["rows"]
    assert revived["followUp"]
    policy.apply(state, dict(action="ack", ref=revived["ref"], nonce=uuid.uuid4().hex), now+4140)
    assert not tick(4200)["rows"][0]["followUp"]
    row.update(at=(now+4260)*1000)
    assert not tick(4260)["rows"]


def forgotten_alerts(policy, fixture, now):
    for kind, age, evidence, advice in (
        ("question", 86400, {}, "answer"),
        ("decision", 86400, dict(question=False, status="blocked"), "blocker"),
        ("notice", 86400, dict(question=False, status="", notice=True), "owner"),
        ("failure", 86400, dict(question=False, status="failed"), "retrying"),
        ("interrupted", 86400, dict(kind="reply", progress="interrupted"), "delegate"),
        ("uncertain", 3600, dict(kind="reply", progress="uncertain"), "receipt"),
        ("ready", 86400, dict(kind="review", progress="returned", report=True), "Verify"),
    ):
        state = dict(policy.initial(), enabled=True)
        if "kind" in evidence:
            record = dict(evidence, id="record", at=now*1000)
            sample = dict(sources=[], tracking=True, records=[record])
        else:
            sample = fixture(now)
            source = sample["sources"][0]
            if kind == "notice":
                source.update(source="ranger")
            source["rows"][0].update(evidence)
        observe(policy, state, sample, now)
        due = now+age
        assert not observe(policy, state, sample, due-61)["rows"][0]["followUp"]
        assert not observe(policy, state, sample, due-1)["rows"][0]["followUp"]
        row, = observe(policy, state, sample, due)["rows"]
        assert row["kind"] == kind and row["followUp"] and advice in row["next"], kind
        assert f"{age // 3600}h" in row["label"]
        if kind in ("question","decision","failure"):
            assert row["lane"] == "Blocker" and row["urgent"]
        else:
            assert row["lane"] == "Follow up" and not row["urgent"]
        for src in sample["sources"]:
            src.update(rows=[], coverage="unavailable")
        sample["tracking"] = False
        assert not any(r["followUp"] for r in observe(policy, state, sample, due+60)["rows"])


def overdue_review(policy, now):
    state = dict(policy.initial(), enabled=True)
    record = dict(kind="review", id="record", at=(now-86400)*1000, progress="active", report=False)
    sample = dict(sources=[], tracking=True, records=[record])
    assert not observe(policy, state, sample, now)["rows"][0]["followUp"]
    follow, = observe(policy, state, sample, now+60)["rows"]
    assert follow["followUp"] and "reviewer" in follow["next"]
    record["report"] = True
    ready, = observe(policy, state, sample, now+120)["rows"]
    assert ready["kind"] == "ready" and not ready["followUp"]


def check_supervision(policy, fixture, stamp):
    now = stamp("2026-12-30T20:00")
    silent_worker(policy, fixture, now)
    forgotten_alerts(policy, fixture, now)
    overdue_review(policy, now)
    print("PASS · repeated evidence, forgotten alerts, review transitions and suppression")
