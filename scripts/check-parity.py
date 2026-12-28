"""Optional wire-format comparison against the sibling Bridge demo."""

import difflib
import fcntl
import json
import os
from pathlib import Path
import pty
import queue
import struct
import subprocess
import tempfile
import termios
import threading
import uuid

ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / "bridge_blood"
STEPS = ["", "pj", "d", "d", "p", "b", "/glossary\r", "x", "f \r", "b", "x"]
QUERIES = [
    ["status"], ["status", "--brief"], ["status", "--all"],
    ["selected"], ["inspect"], ["inspect", '["rex","Mini","release"]'],
    ["inspect", "missing"],
]
REFERENCE = """
import { Workspace } from "./src/workspace.ts";
import { reply } from "./src/tools.ts";
const { steps, queries } = await Bun.stdin.json();
const w = new Workspace(true);
const snapshots = steps.map(keys => {
  for (const k of keys) w.key(k);
  return queries.map(([command, arg]) => {
    const query = { command };
    if (command === "inspect" && arg) query.key = arg;
    if (arg === "--brief") query.brief = true;
    if (arg === "--all") query.all = true;
    return reply(w, query);
  });
});
console.log(JSON.stringify(snapshots));
"""


def drain(master, frames):
    # The TUI ends each full repaint by clearing the rest of the line and screen.
    marker = b"\x1b[K\x1b[J"
    pending = b""
    try:
        while True:
            chunk = os.read(master, 65536)
            if not chunk:
                break
            pending += chunk
            for _ in range(pending.count(marker)):
                frames.put(True)
            pending = pending[-(len(marker) - 1):]
    except OSError:
        # Some systems report EIO when the last slave descriptor closes.
        pass
    finally:
        frames.put(False)


def wait_frame(frames, step):
    try:
        if frames.get(timeout=10):
            return
    except queue.Empty:
        raise TimeoutError(f"No completed frame at step {step}") from None
    raise RuntimeError(f"Demo terminal closed at step {step}")


def pretty(value):
    return json.dumps(value, sort_keys=True, indent=2).splitlines(keepends=True)


def compare(env, expected):
    master, slave = pty.openpty()
    frames = queue.Queue()
    reader = threading.Thread(target=drain, args=(master, frames), daemon=True)
    count = 0
    try:
        fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 32, 128, 0, 0))
        with subprocess.Popen([BINARY, "--demo"], stdin=slave, stdout=slave, env=env) as proc:
            try:
                reader.start()
                wait_frame(frames, "startup")
                for i, keys in enumerate(STEPS):
                    # One key per completed frame avoids relying on PTY input batching.
                    for key in keys:
                        os.write(master, key.encode())
                        wait_frame(frames, i)
                    for j, args in enumerate(QUERIES):
                        reference = expected[i][j]
                        result = subprocess.run([BINARY, *args], env=env,
                                                stdout=subprocess.PIPE, timeout=10)
                        actual = json.loads(result.stdout)
                        if result.returncode != (0 if reference["ok"] else 1) or pretty(actual) != pretty(reference):
                            diff = difflib.unified_diff(pretty(reference), pretty(actual),
                                                        fromfile="Bridge", tofile="Blood")
                            raise AssertionError(f"Step {i} {keys!r}, {args}, exit {result.returncode}\n"
                                                 + "".join(diff))
                        count += 1
            finally:
                if proc.poll() is None:
                    os.write(master, b"\x03")
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
        if proc.returncode:
            raise RuntimeError(f"Demo exited with {proc.returncode}")
    finally:
        os.close(slave)
        if reader.is_alive():
            reader.join(timeout=2)
        os.close(master)
    return count


def main():
    instance = str(uuid.uuid4())
    with tempfile.TemporaryDirectory(prefix="bridge-parity-") as state:
        env = dict(os.environ, XDG_STATE_HOME=state, BRIDGE_INSTANCE=instance, BRIDGE_DEMO="1")
        output = subprocess.check_output(
            ["bun", "-e", REFERENCE], cwd=ROOT.parent / "bridge", env=env,
            input=json.dumps({"steps": STEPS, "queries": QUERIES}).encode(), timeout=20,
        )
        passed = compare(env, json.loads(output))
        if Path(f"/tmp/bridge-blood-{instance}").exists():
            raise RuntimeError("Demo channel directory survived shutdown")
        print(f"{passed}/{len(STEPS) * len(QUERIES)} demo replies matched")


if __name__ == "__main__":
    main()
