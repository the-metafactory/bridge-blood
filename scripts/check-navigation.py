"""Exercise Enter → o against an isolated Rex executable. Never contact a real Rex server."""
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
BIN = Path(os.environ.get("BRIDGE_BIN", ROOT / "bridge_blood")).resolve()


def exercise(tmp):
    def ident(kind):
        return f"{kind}:{uuid.uuid4()}"

    server, client = str(uuid.uuid4()), ident("client")
    src, dst = ident("session"), ident("session")
    here, away = ident("window"), ident("window")
    bridge, target = ident("block"), ident("block")
    app = dict(client_id=client, connection_state="connected", info=dict(kind="app"), session_ids=[src])
    action = dict(name="session.select", kind="client", args=dict(properties={
        field: dict(type="string") for field in ("session_id", "window_id")}))
    worker = dict(name="fixture", pid=409)
    block = dict(block_id=target, host_id=server, window_id=away,
                 placement="placed", creator_name="com.superlogical.terminal")
    home = dict(block, block_id=bridge, window_id=here, owner=client)
    source = dict(session_id=src, label="Bridge fixture", active_window_id=here, clients=[app],
                  windows=[dict(window_id=here, focused_block_id=bridge)])
    window = dict(window_id=away, label="Build", focused_block_id=target)
    inspect = f"block inspect -s {dst} -w {away} {target} --json"
    focus = f"-C {client} do session.select session_id={dst} window_id={away} --json"
    proc_key = f"block call -s {dst} -b {target} process {{}}"
    inventory = {
        "whoami --json": dict(host_id=server, endpoint="unix:///fixture"),
        "ls --json": dict(sessions=[dict(session_id=dst, label="Atlas")]),
        f"block ls -s {dst} --json": dict(blocks=[block]),
        proc_key: dict(foreground=worker),
        f"block call -s {dst} -b {target} program_status {{}}": dict(records=[dict(
            state="blocked", owner=worker, title="Synthetic target", updated_at="2026-11-01T00:00:00Z")]),
        f"session inspect {bridge} --json": source,
        f"session inspect {dst} --json": dict(session_id=dst, label="Atlas", windows=[window]),
        f"block inspect -s {src} -w {here} {bridge} --json": dict(session_id=src, block=home),
        inspect: dict(session_id=dst, block=block),
        f"client inspect {client} --json": dict(client=app, actions=[action]),
        f"block call -s {src} -b {bridge} process {{}}": dict(foreground=dict(pid=0)),
        focus: None,
    }
    fake = tmp / "rex"
    fake.write_text(f"#!{sys.executable}\n" + """import json, sys
assert sys.argv[1:4] == ["--autostart=false","--timeout","1s"]
cmd = ' '.join(sys.argv[4:])
print(cmd, file=open("calls","a"))
print(json.dumps(json.load(open("fixture"))[cmd]))
""")
    fake.chmod(0o700)
    env = dict(PATH=str(tmp), HOME=str(tmp), SOMA_HOME=str(tmp), XDG_STATE_HOME=str(tmp),
               REX_BLOCK=bridge, NO_COLOR="1")
    fixture, log = tmp / "fixture", tmp / "calls"
    fixture.write_text(json.dumps(inventory))
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 32, 46, 0, 0))

    def draw(key=b""):
        if key:
            os.write(master, key)
        data = b""
        end = time.monotonic() + 8
        marker = b"\x1b[?1049l" if key == b"q" else b"\x1b[K\x1b[J"
        while marker not in data:
            assert select.select([master], [], [], max(0, end - time.monotonic()))[0]
            data += os.read(master, 65536)
        return data.replace(b"\x1b[K\r\n", b"").decode()

    proc = subprocess.Popen([BIN, "start"], env=env, cwd=tmp, stdin=slave, stdout=slave)
    try:
        draw()
        for key in (b"f", b" ", b"\r", b"\r"):
            frame = draw(key)
        assert "Synthetic target" in frame
        original = f"block call -s {src} -b {bridge} process {{}}"
        inventory[original]["foreground"]["pid"] = proc.pid
        for change in (
            {inspect: dict(session_id=dst, block=dict(block, window_id=here))},
            {proc_key: dict(foreground=dict(worker, pid=500))},
            {f"session inspect {dst} --json": dict(session_id=dst, label="Atlas",
                                                  windows=[dict(window, focused_block_id=ident("block"))])},
            {f"block inspect -s {src} -w {here} {bridge} --json":
                dict(session_id=src, block=dict(home, owner=ident("client")))},
            {original: dict(foreground=dict(pid=1))},
            {f"client inspect {client} --json": dict(client=app, actions=[])},
            {f"session inspect {bridge} --json": dict(source, clients=[app, dict(app, client_id=ident("client"))])},
            {},
        ):
            fixture.write_text(json.dumps(inventory | change))
            log.write_text("")
            frame = draw(b"o")
            calls = log.read_text().splitlines()
            assert all(c in inventory for c in calls)
            assert calls.count(focus) == (0 if change else 1)
            if not change:
                assert calls[-1] == focus and calls.count(inspect) == calls.count(proc_key) == 2
                assert "Requested Atlas" in frame
            elif original in change:
                assert "Atlas / Build" in frame and "Bridge fixture" in frame
        draw(b"q")
        assert proc.wait(timeout=4) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
        os.close(slave)
        os.close(master)


with tempfile.TemporaryDirectory(prefix="bridge-navigation-") as scratch:
    exercise(Path(scratch))
    print("PASS · scoped client selection, changed panes, ambiguous clients and manual return")
