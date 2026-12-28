"""Exercise native Bridge refresh and selection using synthetic Rex and Soma. Ignore any loopback Ranger readings."""
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import struct
import subprocess
import sys
import tempfile
import termios
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
ASK, BUILD, NEW, OLD = "Approve staging", "Compile assets", "Fresh report", "Old report"


def fixtures(tmp):
    registry = tmp / "memory/STATE/work.json"
    registry.parent.mkdir(parents=True)
    registry.write_text('{"sessions":{}}')
    # Static replies keyed by exact argv keep the synthetic executable read-only.
    server = str(uuid.uuid4())
    session, window = ["%s:%s" % (kind, uuid.uuid4()) for kind in ("session", "window")]
    panes = []
    responses = {"whoami --json": dict(host_id=server, endpoint="unix:///fixture"),
                 "ls --json": dict(sessions=[dict(session_id=session, label="Synthetic")])}
    owner = dict(name="worker", pid=123)
    for title, state, hours in [(NEW, "done", 1), (BUILD, "working", 2),
                               (OLD, "done", 72), (ASK, "blocked", 3)]:
        block = "block:" + str(uuid.uuid4())
        panes.append(dict(host_id=server, block_id=block, window_id=window, placement="placed",
                          creator_name="com.superlogical.terminal"))
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600 * hours))
        args = f"block call -s {session} -b {block} "
        responses[args + "process {}"] = dict(foreground=owner)
        responses[args + "program_status {}"] = dict(records=[
            dict(title=title, state=state, owner=owner, updated_at=stamp)])
    responses[f"block ls -s {session} --json"] = dict(blocks=panes)
    fake = tmp / "rex"
    fake.write_text(f"#!{sys.executable}\n" + """import json, sys
data = json.load(open("inventory"))
print(json.dumps(data[" ".join(sys.argv[4:])]))""")
    fake.chmod(0o700)

    def inventory(include_worker):
        responses[f"block ls -s {session} --json"]["blocks"] = panes if include_worker else panes[:1] + panes[2:]
        (tmp / "inventory").write_text(json.dumps(responses))

    return inventory


def exercise(tmp):
    binary = Path(os.environ.get("BRIDGE_BIN", ROOT / "bridge_blood")).resolve()
    inventory = fixtures(tmp)
    inventory(True)
    env = dict(PATH=str(tmp), HOME=str(tmp), XDG_STATE_HOME=str(tmp), SOMA_HOME=str(tmp),
               BRIDGE_INSTANCE=str(uuid.uuid4()), NO_COLOR="1")
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 40, 150, 0, 0))

    def frame(key=b""):
        if key:
            os.write(master, key)
        data = b""
        end = time.monotonic() + 10
        end_marker = b"\x1b[?1049l" if key == b"q" else b"\x1b[K\x1b[J"
        while end_marker not in data:
            if not select.select([master], [], [], max(0, end - time.monotonic()))[0]:
                raise TimeoutError(f"No redraw after {key!r}")
            data += os.read(master, 65536)
        return data.decode()

    def query(*args, error=None):
        proc = subprocess.run([binary, *args], cwd=tmp, env=env, stdout=subprocess.PIPE, timeout=8)
        result = json.loads(proc.stdout)
        assert proc.returncode == int(error is not None) and result.get("error") == error, args
        return result

    def titles(*scope):
        return [row["title"] for row in query("status", *scope)["rows"] if row["source"] == "rex"]

    def refresh(present):
        inventory(present)
        return frame(b"r")

    proc = subprocess.Popen([binary, "start"], cwd=tmp, env=env, stdin=slave, stdout=slave)
    try:
        frame()
        assert titles() == [ASK, BUILD, NEW]
        assert titles("--all") == titles("--brief") == [ASK, BUILD, NEW, OLD]
        # Keep incidental dashboard entries out of positional navigation checks.
        for key in (b"f", b" ", b"\r"):
            frame(key)
        assert OLD not in frame(b"t") and OLD not in titles()
        assert OLD in frame(b"t") and OLD in titles()
        collapsed = frame(b"t")
        assert OLD not in collapsed and OLD not in titles()
        assert collapsed.index(ASK) < collapsed.index(BUILD) < collapsed.index(NEW)

        frame(b"j")
        worker = query("selected")["item"]
        assert worker["title"] == BUILD
        assert "Lost highlight" in refresh(False)
        lost = query("selected", error="no-selection")
        assert lost["highlightedKey"] is None and lost["targetKey"] is None
        refresh(True)
        assert query("selected")["item"]["key"] == worker["key"]

        refresh(False)
        frame(b"\x1b[A")
        assert query("selected")["item"]["title"] == ASK
        refresh(True)
        frame(b"j")
        assert query("selected")["item"]["key"] == worker["key"]
        frame(b"p")
        assert "Pin unavailable" in refresh(False)
        frame(b"j")
        missing = query("selected", error="pin-unavailable")
        assert missing["pinnedKey"] == worker["key"] and "item" not in missing
        query("inspect", error="pin-unavailable")
        frame(b"p")
        assert query("selected")["item"]["title"] == NEW
        frame(b"q")
        assert proc.wait(timeout=5) == 0
        assert not Path("/tmp/bridge-blood-" + env["BRIDGE_INSTANCE"]).exists()
        print("PASS · native priority, old turns, lost highlight, restore, arrow/j recovery, lost pin")
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        os.close(slave)
        os.close(master)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="bridge-refresh-") as scratch:
        exercise(Path(scratch))
