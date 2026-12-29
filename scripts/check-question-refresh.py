"""Check both inventory paths against inert OSC 7501 fixtures on a private Rex socket."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
PROBE = '''
namespace bridge_blood
pub fn main() -> u8 {
    provide { std.sys.Host, std.os.Libc } {
        let id = std.os.env("TEST_HOST") ?? return 2
        for route in ["","fixture"] {
            let w = workspace(false)
            let reading = inventory("Fixture",Pair {},id,route,std.sys.Clock.now())
            replace_data(mut w,[reading])
            std.sys.Stdio.write_out(reply(w,["status","--brief"])) ?? return 1
            std.sys.Stdio.write_out("\\n") ?? return 1
        }
        0
    }
}
'''
AGENT = r'''
#include <stdio.h>
#include <unistd.h>
#include <string.h>
int main(int argc, char **argv) {
    if (argc != 2) return 1;
    fputs("\033]7501;state=done:app=claude\033\\", stdout);
    if (!strcmp(argv[1], "numbered")) {
        puts("⏺ Completed.\nQuestions for you\n"
             "- Q28: Should I start fixture-secret?\n- Q29: Should I do more?\n"
             "────────────────────\n❯ Suggested text\n────────────────────");
    } else if (!strcmp(argv[1], "compacted") || !strcmp(argv[1], "restored-only")) {
        if (!strcmp(argv[1], "compacted"))
            puts("⏺ Q30: Should I update those items? I recommend yes. The dates changed.");
        else
            puts("⏺ The schedule is current.");
        puts("⎿  Referenced file fixture-secret/plan.md\n"
             "⎿  Referenced file fixture-secret/notes.md\n"
             "⎿  Referenced file fixture-secret/examples.md\n"
             "⎿  Referenced file fixture-secret/changes.md\n"
             "⎿  Skills restored (fixture)\n\n"
             "∷ Compacted while idle, before the prompt cache expired · turn off with \"idleCompaction\": false in settings.json\n\n"
             "────────────────────\n❯ yes, update them\n────────────────────\n? for shortcuts");
    } else {
        puts("⏺ Teammate report: fixture-secret checks passed…");
        if (!strcmp(argv[1], "standalone"))
            puts("⏺ Should I publish fixture-secret?");
        else
            puts("⏺ The draft is ready.");
        puts("new task? /clear to save 119.2k tokens\n"
             "────────────────────\n❯\n────────────────────\n? for shortcuts");
    }
    fflush(stdout);
    sleep(45);
}
'''
PROXY = '''
import os, sys, subprocess
a = sys.argv[1:]
if "-S" in a:
    i = a.index("-S")
    assert a[i+1] == "fixture"
    del a[i:i+2]
assert not any('format' in arg or 'capture' in arg for arg in a)
res = subprocess.run([os.environ["TEST_REX"], "-S", os.environ["TEST_SOCKET"], *a],
                     capture_output=True, timeout=5)
if any(marker in res.stdout + res.stderr for marker in (b"fixture-secret", b"119.2k tokens", b"yes, update them", b"idleCompaction", b"Should I update those items")):
    open("leak","w").close()
    sys.exit(1)
sys.stdout.buffer.write(res.stdout)
sys.exit(res.returncode)
'''


def exercise(tmp):
    for path in [*ROOT.glob("*.blood"), ROOT/"rex/bridge_questions.lua", ROOT/"rex/bridge_detect.lua"]:
        shutil.copyfile(path, tmp/path.name)
    (tmp/"main.blood").write_text(PROBE)
    probe = tmp/"probe"
    subprocess.run(["blood", "build", "-o", probe], cwd=tmp, check=True, timeout=90)
    agent = tmp/"claude"
    subprocess.run(["cc", "-x", "c", "-o", agent, "-"], input=AGENT, text=True, check=True)
    proxy = tmp/"rex"
    proxy.write_text(f"#!{sys.executable}\n" + PROXY)
    proxy.chmod(0o700)
    sock, config = tmp/"test.sock", tmp/"init.lua"
    config.write_text('require("bridge_detect")\n')
    env = dict(PATH=str(tmp), HOME=str(tmp), XDG_CONFIG_HOME=str(tmp), SHELL="/bin/sh",
               TEST_SOCKET="unix://"+str(sock), TEST_REX=shutil.which("rex"))
    command = [env["TEST_REX"], "--autostart=false", "-S", env["TEST_SOCKET"]]
    server = subprocess.Popen([env["TEST_REX"], "server", "run", "--listen", env["TEST_SOCKET"],
                               "--restore=false", "--config", config, "--state-dir", tmp], env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def run(*args):
        return subprocess.check_output([*command, *args], env=env, timeout=5)

    try:
        for _ in range(150):
            if sock.is_socket() or server.poll() is not None:
                break
            time.sleep(.02)
        assert sock.is_socket()
        env["TEST_HOST"] = json.loads(run("whoami", "--json"))["host_id"]
        cases = {}
        positives = ("numbered", "standalone", "compacted")
        for case in (*positives, "chrome", "restored-only"):
            created = json.loads(run("new", case, "--shell=none", "--json", "--", agent, case))
            session = created["session_id"]
            cases[session] = case
            window = created["initial_windows"][0]
            block = window["block_ids"][0]
            for _ in range(40):
                records = json.loads(run("block", "call", "-s", session, "-b", block, "program_status", "{}"))
                if records.get("records"):
                    break
                time.sleep(.02)
            record = records["records"][0]
            expected_args = dict(host=env["TEST_HOST"], window=window["window_id"],
                                 name="claude", pid=record["owner"]["pid"], at=record["updated_at"])
            for mismatch in ({}, {"pid": 1}, {"name": "codex"}, {"at": "stale"},
                             {"window": "other"}, {"host": "foreign"}):
                action = dict(action="bridge_detect", block_id=block, args=expected_args | mismatch)
                response = json.loads(run("api", "call", "-s", session, "client.action", json.dumps(action)))
                assert response == {"client_actions": [], "result": {"pending": case in positives and not mismatch, "checked": not mismatch}}, (case, mismatch)
        for expected in (True, False):
            if not expected:
                config.write_text("")
                run("config", "reload")
            output = subprocess.check_output([probe], cwd=tmp, env=env, timeout=10)
            assert not (tmp/"leak").exists() and b"fixture-secret" not in output
            assert len(output.splitlines()) == 2
            for line in output.splitlines():
                view = json.loads(line)
                assert len(view["rows"]) == len(cases)
                assert {row["sessionId"] for row in view["rows"]} == set(cases)
                for item in view["rows"]:
                    case = cases[item["sessionId"]]
                    pending = expected and case in positives
                    assert item["state"] == ("decision" if pending else "review"), case
                    assert item.get("pendingQuestions", False) == pending, case
                assert len(view["attention"]) == (len(positives) if expected else 0)
    finally:
        server.terminate()
        server.wait(timeout=5)


with tempfile.TemporaryDirectory(prefix="bridge-questions-", dir="/tmp") as scratch:
    exercise(Path(scratch))
    print("PASS · numbered, standalone and compacted questions, prompt hints excluded, both routes, no text leaks, fallback")
