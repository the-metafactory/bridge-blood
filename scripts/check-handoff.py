"""Exercise the simulated handoff through the built CLI with no real tools on PATH."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get("BRIDGE_BIN", ROOT / "bridge_blood")).resolve()


def run(tmp, *args, code=0):
    env = dict(PATH=str(tmp), HOME=str(tmp), XDG_STATE_HOME=str(tmp), SOMA_HOME=str(tmp),
               TMPDIR=str(tmp), BRIDGE_LAPTOP_REX="fixture", NO_COLOR="1")
    result = subprocess.run([BIN, "handoff", *args], cwd=tmp, env=env, timeout=3,
                            stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert result.returncode == code, (args, result.returncode)
    assert not (tmp / "attempt").exists(), args
    return result.stdout


def check(tmp, scenario):
    data = json.loads(run(tmp, "--demo", scenario, "--json"))
    assert data["ok"] is True and data["demo"] is True and data["simulated"] is True
    assert data["scenario"] == scenario
    text = run(tmp, "--demo", scenario)
    assert text.startswith("SIMULATED HANDOFF · " + scenario)
    assert "No work dispatched." in text
    assert all(len(line) <= 44 for line in text.splitlines())
    if scenario == "reconnect":
        assert json.loads(run(tmp, "--demo", "--json")) == data
        assert run(tmp, "--demo") == text
    states = ["queued", "issued", "received", "accepted"]
    if scenario == "expired":
        states.append("expired")
    elif scenario == "recovered":
        states += ["disconnected", "recovered", "started", "completed", "verified"]
    else:
        states += ["started", "disconnected", "disconnected", "reconciled", "completed",
                   "verified" if scenario == "reconnect" else "unverified"]
    steps = data["steps"]
    assert [s["state"] for s in steps] == states
    assert len({s["requestId"] for s in steps}) == 1 and steps[0]["requestId"]
    assert all(s["revision"] == "A" for s in steps)
    # Check each human-readable step against its own receipt, ignoring line wrapping.
    blocks = text.strip().split("\n\n")[1:]
    assert len(blocks) == len(steps)
    for i, step in enumerate(steps):
        assert step["owner"] == ("Mini" if i < 3 else "Mira")
        assert type(step["starts"]) is int and step["starts"] == states[:i+1].count("started")
        for field in ("event", "evidence", "nextAction"):
            assert step[field].strip()
        expected = (f'{i+1}. {step["event"]} State · {step["state"]} Owner · {step["owner"]} '
                    f'Evidence · {step["evidence"]} Next · {step["nextAction"]} '
                    f'Starts · {step["starts"]} · {step["requestId"]} · revision {step["revision"]}')
        assert " ".join(blocks[i].split()) == expected, (scenario, i)
    if scenario in ("reconnect", "incomplete"):
        assert steps[6]["event"] == "Replay ignored"
    if scenario == "recovered":
        assert steps[5]["event"] == "Recovery confirmed"
        evidence = steps[5]["evidence"].lower()
        assert "authoriz" in evidence and "independent" in evidence and "no start" in evidence
        assert "original request" in steps[5]["nextAction"].lower()
    if scenario == "expired":
        assert "no start" in steps[-1]["evidence"].lower() and "24h" in steps[-1]["evidence"]
        assert "ask" in steps[-1]["nextAction"].lower()
    if scenario != "expired":
        assert "B" in steps[states.index("started")]["evidence"]
        assert "25" in steps[states.index("completed")]["evidence"]
    if states[-1] == "verified":
        assert "approval" in steps[-1]["nextAction"].lower()
    if scenario == "incomplete":
        assert "tests" in steps[-1]["evidence"].lower()
        assert "approval to request missing evidence" in steps[-1]["nextAction"].lower()


with tempfile.TemporaryDirectory(prefix="bridge-handoff-") as scratch:
    tmp = Path(scratch)
    for tool in ("rex", "ssh", "curl", "codex", "claude", "soma", "ranger", "myelin"):
        path = tmp / tool
        path.write_text("#!/bin/sh\n: > attempt\nexit 99\n")
        path.chmod(0o700)
    tools = set(tmp.iterdir())
    for scenario in ("reconnect", "expired", "incomplete", "recovered"):
        check(tmp, scenario)
    for bad in ((), ("reconnect",), ("--live",), ("--demo", "dispatch"), ("--demo", "--demo"),
                ("--demo", "expired", "reconnect"), ("--demo", "reconnect", "--send")):
        assert "usage" in run(tmp, *bad, code=2).lower()
        error = json.loads(run(tmp, *bad, "--json", code=2))
        assert error["ok"] is False and error["error"] == "usage" and "steps" not in error
    assert set(tmp.iterdir()) == tools
    print("PASS · simulated handoff ownership, replay, expiry, evidence and invalid commands")
