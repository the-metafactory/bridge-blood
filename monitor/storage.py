"""Single-writer transactions and a disposable, read-only view for Blood."""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import stat
import tempfile

from policy import LABEL, initial, token, view

BASE = Path(os.getenv("XDG_STATE_HOME", ""))
if not BASE.is_absolute():
    BASE = Path.home()/".local/state"
ROOT = BASE/"bridge-blood/monitor"
LIMIT = 8*1024*1024


def check(st, kind):
    if st.st_uid != os.getuid() or not kind(st.st_mode) or st.st_mode & 0o077:
        raise ValueError("Unsafe monitoring storage")


def prepare():
    BASE.mkdir(parents=True, exist_ok=True)
    for folder in (ROOT.parent, ROOT):
        folder.mkdir(mode=0o700, exist_ok=True)
        check(folder.lstat(), stat.S_ISDIR)


def read(name, default):
    try:
        fd = os.open(ROOT/name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return default
    with os.fdopen(fd, "rb") as stream:
        check(os.fstat(fd), stat.S_ISREG)
        data = stream.read(LIMIT+1)
    if len(data) > LIMIT:
        raise ValueError("Monitoring state exceeds limit")
    return json.loads(data)


def save(name, value):
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()
    if len(raw) > LIMIT:
        raise ValueError("Monitoring state exceeds limit")
    with tempfile.NamedTemporaryFile(dir=ROOT, delete=False) as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, ROOT/name)


@contextmanager
def lock(name, wait=True):
    prepare()
    fd = os.open(ROOT/name, os.O_RDWR | os.O_NOFOLLOW | os.O_CREAT, 0o600)
    try:
        check(os.fstat(fd), stat.S_ISREG)
        fcntl.flock(fd, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        yield
    finally:
        os.close(fd)


@contextmanager
def transaction(refresh=None, *, readonly=False):
    with lock("writer.lock"):
        obj = read("ledger.json", None)
        if obj is None:
            if (ROOT/"initialized").exists():
                raise ValueError("Missing monitor ledger")
            data = initial()
        else:
            data = obj["data"]
            if data["version"] != 1 or obj["checksum"] != token(data):
                raise ValueError("Monitor ledger integrity failure")
        yield data
        if readonly:
            return
        save("ledger.json", dict(data=data, checksum=token(data)))
        if obj is None:
            save("initialized", True)
        if refresh is not None:
            publish(view(data, refresh), refresh)


def save_view(banner, now, *, fresh=False, rows=(), brief=(), daily=(), daily_until=0, peer=""):
    save("view.json",dict(peerBuild=peer, banner=banner, updated=now, fresh=fresh, rows=rows, brief=brief, daily=daily, dailyUntil=daily_until))


def publish(snapshot, now):
    rows = snapshot["rows"]
    count = len(snapshot["pending"])
    if not snapshot["fresh"]:
        banner = "Monitor paused or stale"
    elif count:
        banner = f'{count} urgent · {LABEL.get(rows[0].get("kind"),"Alert")}'
    else:
        banner = f'{sum(bool(r.get("actionable")) for r in rows)} to act · {len(rows)} open'
    if snapshot["brief"]:
        banner += " · briefing"
    if read("presentation.json", {}).get("status") == "permission denied":
        banner += " · Last notification denied · Settings → Notifications → Bridge Ivy"
    save_view(banner, now, fresh=snapshot["fresh"], rows=rows, brief=snapshot["brief"],
              peer=snapshot.get("build", ""), daily=snapshot.get("daily", []), daily_until=snapshot.get("dailyUntil", 0))
