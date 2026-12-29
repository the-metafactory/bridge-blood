"""Shared terminal setup and bounded frame reads for Bridge integration checks."""
import fcntl
import os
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
