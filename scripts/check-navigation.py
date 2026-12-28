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
    app = dict(client_id=client, connection_state="connected", info=dict(kind="app",label="Slate",platform="ios"), session_ids=[src])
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
    remember = (f"do -s {src} -b {bridge} bridge_remember client_id={client} "
                f"session_id={src} window_id={here} block_id={bridge} --json")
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
        remember: dict(ok=True),
    }
    fake = tmp / "rex"
    fake.write_text(f"#!{sys.executable}\n" + """import json, os, sys
assert sys.argv[1:4] == ["--autostart=false","--timeout","1s"]
cmd = ' '.join(sys.argv[4:])
print(cmd, file=open("calls","a"))
if "bridge_remember" in cmd: assert "REX_CLIENT" not in os.environ
reply = json.load(open("fixture"))[cmd]
if reply == "empty": sys.exit(0)
if reply == "refuse": sys.exit("Error: Rex for iOS is not accepting actions. Turn on Remote Control in its Settings under General. private-marker")
if cmd.startswith("session inspect ") and "clients" in reply:
    import uuid
    for c in reply["clients"]: c.pop("session_ids", None)
    reply["clients"].append(dict(client_id="client:"+str(uuid.uuid4()),
                                 connection_state="connected",info=dict(kind="cli")))
print(json.dumps(reply))
""")
    fake.chmod(0o700)
    env = dict(PATH=str(tmp), HOME=str(tmp), SOMA_HOME=str(tmp), XDG_STATE_HOME=str(tmp),
               REX_BLOCK=bridge, REX_CLIENT=client, NO_COLOR="1")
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
            {f"block inspect -s {src} -w {here} {bridge} --json":
                dict(session_id=src, block=dict(home, owner=ident("client")))},
            {original: dict(foreground=dict(pid=1))},
            {f"client inspect {client} --json": dict(client=app, actions=[])},
            {},
        ):
            fixture.write_text(json.dumps(inventory | change))
            log.write_text("")
            frame = draw(b"o")
            calls = log.read_text().splitlines()
            assert all(c in inventory for c in calls)
            assert calls.count(focus) == calls.count(remember) == (0 if change else 1)
            if not change:
                assert calls[-2:] == [focus, remember] and calls.count(inspect) == calls.count(proc_key) == 2
                assert "Requested Atlas" in frame and "Cmd+Shift+B" in frame
            elif original in change:
                assert "Atlas / Build" in frame and "Bridge fixture" in frame
        # Ownership chooses terminal size, not the destination for a keyboard request.
        second, third = ident("client"), ident("client")
        mac = dict(app, client_id=second, info=dict(kind="app", label="Desk", platform="macos"))
        other = dict(mac, client_id=third, info=dict(kind="app", label="Studio", platform="macos"))
        select_mac = focus.replace(client, second)
        remember_mac = remember.replace(client, second)
        attached = f"session inspect {bridge} --json"
        many = {
            attached: dict(source, clients=[other, app, mac]),
            f"client inspect {second} --json": dict(client=mac, actions=[action]),
            f"client inspect {third} --json": dict(client=other, actions=[action]),
            select_mac: "empty",
            remember_mac: dict(ok=True),
        }

        def prepare(changes):
            fixture.write_text(json.dumps(inventory | changes))
            log.write_text("")

        def switches():
            calls = log.read_text().splitlines()
            assert all(c in inventory or c in many for c in calls)
            return [c for c in calls if "session.select" in c or "bridge_remember" in c]

        for missing in ("refuse", "empty", None, dict(ok=False), dict(ok="true")):
            prepare({remember: missing})
            frame = draw(b"o")
            assert switches() == [focus, remember] and "Requested Atlas" in frame
            assert "Cmd+Shift+B" not in frame and "Return via Rex picker" in " ".join(frame.split())
            assert "private-marker" not in frame

        prepare(many)
        prompt = draw(b"o\r")
        assert "CHOOSE REX CLIENT" in prompt and not switches()
        assert "› Slate" in prompt
        assert all(label in prompt for label in ("Slate", "Desk", "Studio"))
        draw(b"b")
        assert not switches()
        draw(b"o")
        draw(b"j")
        assert not switches()
        prepare(many | {attached: dict(source, clients=[app, mac, other])})
        assert "Requested Atlas" in draw(b"\r") and switches() == [select_mac, remember_mac]
        for change in ({attached: source}, {proc_key: dict(foreground=dict(worker, pid=890))},
                       {attached: dict(source, clients=[app, dict(mac, client_id=ident("client")), other])},
                       {attached: dict(source, clients=[app, dict(mac, info=dict(mac["info"],label="Different")), other])},
                       {f"client inspect {second} --json": dict(client=dict(mac, session_ids=[]), actions=[action])}):
            prepare(many)
            draw(b"o")
            draw(b"j")
            prepare(many | change)
            draw(b"\r")
            assert not switches()
        prepare(many | {focus: "refuse"})
        assert "› Slate" in draw(b"o") and not switches()
        refusal = draw(b"\r")
        assert "Settings → General → Remote Control" in " ".join(refusal.split())
        assert "private-marker" not in refusal and switches() == [focus]
        prepare({f"session inspect {dst} --json": dict(session_id=dst, label="Atlas",
                                                       windows=[dict(window, focused_block_id=ident("block"))])})
        assert "tap" in draw(b"o").lower() and switches() == [focus, remember]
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
    print("PASS · scoped client selection, changed panes, ambiguous clients, per-client return and manual fallback")
