"""Shared terminal setup and bounded frame reads for Bridge integration checks."""
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import struct
import termios
import time

REDRAW = b"\x1b[J"


def open_terminal(rows, cols):
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    return master, slave


def read_frame(master, expected, key, end):
    if key:
        os.write(master, key.encode())
    buf = bytearray()
    deadline = time.monotonic() + 15
    while end not in buf:
        remaining = deadline - time.monotonic()
        assert remaining > 0 and select.select([master], [], [], remaining)[0], (expected, buf)
        chunk = os.read(master, 65536)
        assert chunk, (expected, buf)
        buf.extend(chunk)
    result = buf.decode()
    assert expected in result, (expected, result)
    return result


def write_inbox_view(env, label, link, urgent=False):
    directory = Path(env["XDG_STATE_HOME"])/"bridge-blood/monitor"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.parent.chmod(0o700)
    file = directory/"view.json"
    row = dict(ref="a"*32+".1", label=label, urgent=urgent, link=link)
    view = dict(fresh=True, updated=int(time.time()), brief=[], rows=[row],
                banner="1 urgent" if urgent else "1 open")
    file.write_text(json.dumps(view))
    file.chmod(0o600)
    return file, view
