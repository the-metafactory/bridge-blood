"""Check the native suggestion and proposal demos without access to live tools on PATH."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BIN = Path(os.environ.get("BRIDGE_BIN", ROOT / "bridge_blood")).resolve()
CASES = {
    "atlas-accessibility": ("continue", "atlas", (False, False, True)),
    "grove-preview": ("new", None, (True, True, True)),
    "orbit-notes": ("explore", None, (False, False, False)),
}


def run(tmp, *args, code=0):
    env = dict.fromkeys(("PATH", "HOME", "XDG_STATE_HOME", "SOMA_HOME", "TMPDIR"), str(tmp))
    result = subprocess.run([BIN, *args], cwd=tmp, env=env, stdin=subprocess.DEVNULL,
                            capture_output=True, text=True, timeout=3)
    assert result.returncode == code, (args, result.returncode)
    assert not (tmp / "attempt").exists(), args
    return result.stdout


def preview(tmp, command, *options):
    args = command, "--demo", *options
    body = json.loads(run(tmp, *args, "--json"))
    assert body["ok"] is True and body["demo"] is True and body["simulated"] is True
    text = run(tmp, *args)
    heading = "SUGGESTIONS" if command == "suggest" else "PROPOSAL"
    if "--brief" in options:
        heading = "BRIEFING"
    assert text.startswith("SIMULATED " + heading)
    assert "No changes made." in text and all(len(line) <= 44 for line in text.splitlines())
    return body, " ".join(text.split())


def check(tmp):
    body, listing = preview(tmp, "suggest")
    rows = body["suggestions"]
    assert [s["id"] for s in rows] == list(CASES)
    assert "Create ·" not in listing
    # Both new and exploratory leads share one slot outside unfinished work.
    brief, summary = preview(tmp, "suggest", "--brief")
    assert brief["briefing"] is True and "briefing" not in body
    assert all("scope" not in item for item in rows)
    assert summary.count("Next · ") == 2 and "Next · " not in listing
    expected_brief = []
    assert [s["kind"] for s in brief["suggestions"]] == ["continue", "new"]
    for record in (brief, *brief["suggestions"]):
        assert {"attention", "decision", "decisions", "decisionCount", "needsYou"}.isdisjoint(record)
    assert "Ideas only. No decision counts." in summary
    assert summary.index(rows[0]["id"]) < summary.index(rows[1]["id"])
    assert rows[2]["id"] not in summary and rows[2]["title"] not in summary
    assert len(summary) < len(listing) and "Create ·" not in summary
    for item in rows:
        key = item["id"]
        kind, project, flags = CASES[key]
        assert (item["kind"], item["projectId"]) == (kind, project)
        refs = item["provenance"]
        assert refs and len(refs) == len(set(refs))
        sources = set()
        for ref in refs:
            origin, _, detail = ref.partition(" · ")
            assert origin.strip() and detail.strip()
            sources.add(origin)
        if kind == "continue":
            assert sources == {"Operator idea", "Project", "GitHub issue", "Map"}
            assert project in item["reason"].lower() and "GitHub issue · Atlas #42" in refs
        elif kind == "new":
            assert sources == {"Operator idea"} and "repository" in item["reason"].lower()
        else:
            assert sources == {"Soma memory", "Recurring theme"}
        result, text = preview(tmp, "propose", key)
        assert all(other not in text for other in CASES if other != key)
        plan = result["proposal"]
        assert all(plan[k] == v for k, v in item.items())
        for value in (key, item["title"], item["reason"], *refs):
            assert value.strip() and value in listing and value in text, (key, value)
        assert plan["scope"].strip() and plan["scope"] in text
        if kind in ("continue", "new"):
            expected_brief.append({**item, "scope": plan["scope"]})
            assert f'{key} · {kind} Next · {plan["scope"]}' in summary
            assert all(ref in summary for ref in refs)
        assert plan["state"] == "awaitingApproval" and plan["requiresApproval"] is True
        assert "Awaiting approval." in text
        expected = dict(zip(("repo", "map", "rex"), flags))
        assert plan["create"].keys() == expected.keys()
        assert all(plan["create"][k] is v for k, v in expected.items())
        setup = [label for label, flag in zip(("repository", "map", "Rex session"), flags) if flag]
        assert "Create · " + (", ".join(setup) or "nothing") in text
    assert brief == {**body, "briefing": True, "suggestions": expected_brief}
    assert preview(tmp, "suggest") == (body, listing)

    for args in (("suggest",), ("propose", "grove-preview"), ("suggest", "--live"),
                 ("suggest", "--demo", "extra"), ("propose", "--demo"),
                 ("suggest", "--brief"), ("suggest", "--brief", "--demo"),
                 ("suggest", "--demo", "--brief", "--brief"), ("propose", "--demo", "--brief"),
                 ("propose", "--demo", "grove-preview", "--brief"),
                 ("propose", "--demo", "orbit-notes", "--approve"), ("propose", "--demo", "--apply")):
        assert "Usage:" in run(tmp, *args, code=2)
        assert json.loads(run(tmp, *args, "--json", code=2)) == {"ok": False, "error": "usage"}
    misplaced = run(tmp, "suggest", "--demo", "--json", "--brief", code=2)
    assert json.loads(misplaced) == {"ok": False, "error": "usage"}
    for invalid in ("atlas", "Atlas-accessibility", "1", "grove-preview-extra"):
        args = "propose", "--demo", invalid
        assert "Unknown suggestion ID" in run(tmp, *args, code=2)
        assert json.loads(run(tmp, *args, "--json", code=2)) == {"ok": False, "error": "unknown-id"}


with tempfile.TemporaryDirectory(prefix="bridge-suggestions-") as scratch:
    tmp = Path(scratch)
    for tool in ("git", "gh", "rex", "ranger", "soma", "curl", "ssh", "claude", "codex"):
        path = tmp / tool
        path.write_text("#!/bin/sh\n: > attempt\nexit 99\n")
        path.chmod(0o700)
    tools = set(tmp.iterdir())
    check(tmp)
    assert set(tmp.iterdir()) == tools
    print("PASS · suggestion briefing, evidence, exact selection, setup choices and approval boundary")
