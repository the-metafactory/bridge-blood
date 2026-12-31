"""Compare bounded, regular worktree files to HEAD without executing git filters."""
import difflib
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import time

from insights import clean, inspect, REX, ENV


def git(root, *args):
    return subprocess.check_output(["/usr/bin/git","--no-pager","-c","core.fsmonitor=false",
                                    "-c","core.hooksPath=/dev/null",*args],cwd=root,
        env=dict(PATH="/usr/bin:/bin",GIT_CONFIG_NOSYSTEM="1",GIT_CONFIG_GLOBAL="/dev/null",
                 GIT_OPTIONAL_LOCKS="0",GIT_NO_LAZY_FETCH="1",GIT_NO_REPLACE_OBJECTS="1"),
        stderr=subprocess.DEVNULL,timeout=.7)


def diff(group):
    agent, pid, cwd, block, session = group
    if agent not in ("codex","claude") or not os.path.isabs(cwd) or str(Path(cwd).resolve())!=cwd:
        raise ValueError()
    proc = json.loads(subprocess.check_output(REX+["block","call","-s",session,"-b",block,"process"],
                                      env=ENV,stderr=subprocess.DEVNULL,timeout=.5))["foreground"]
    if (proc["name"],str(proc["pid"]),proc["cwd"]) != (agent,pid,cwd):
        raise ValueError()
    root = Path(cwd)
    while not (root/".git").exists() and root != root.parent:
        root = root.parent
    if git(root,"rev-parse","--show-toplevel").decode().rstrip("\n")!=str(root):
        raise ValueError()
    result,_ = inspect(group)
    paths = result.get("changes","").splitlines()
    observed = set()
    for name in paths:
        try:
            observed.add(str((Path(cwd)/name).relative_to(root)))
        except ValueError:
            pass
    return compare(root, observed)


def tracked_files(root, head):
    candidates = {}
    for entry in git(root, "ls-tree", "-rzl", head).split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        mode, _, sha, size = meta.split()
        if mode.startswith(b"100"):
            candidates[os.fsdecode(name)] = (sha.decode(), int(size), mode.decode())
    for entry in git(root, "ls-files", "--stage", "-z").split(b"\0"):
        if not entry:
            continue
        meta, name = entry.split(b"\t", 1)
        if meta.startswith(b"100"):
            candidates.setdefault(os.fsdecode(name), ("", 0, ""))
    return candidates


MAX_FILE = 256000


def read_regular(path):
    """Return bytes and Git mode, or None for a missing file. Unsafe reads raise."""
    if ".." in path.parts or path.resolve() != path:
        raise ValueError("Unsafe path")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None, ""
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_FILE:
            raise ValueError("Skipped file")
        with os.fdopen(fd, "rb", closefd=False) as file:
            raw = file.read(MAX_FILE + 1)
        if len(raw) > MAX_FILE:
            raise ValueError("Oversized file")
        return raw, "100755" if st.st_mode & stat.S_IXUSR else "100644"
    finally:
        os.close(fd)


def matches_blob(raw, sha):
    if raw is None:
        return not sha
    digest = hashlib.new("sha1" if len(sha) == 40 else "sha256")
    digest.update(b"blob %d\0" % len(raw))
    digest.update(raw)
    return digest.hexdigest() == sha


def render_delta(before, raw, lines):
    if b"\0" in before or b"\0" in (raw or b""):
        lines.append("Binary change")
        return
    delta = difflib.unified_diff(before.decode(errors="replace").splitlines(keepends=True),
              (raw or b"").decode(errors="replace").splitlines(keepends=True),
              "HEAD", "deleted" if raw is None else "disk", n=2)
    for line in delta:
        if len(lines) > 500:
            lines.append("Diff truncated")
            break
        safe = clean(line, 240)
        if safe == "[sensitive content hidden]":
            lines.append(safe)
        else:
            lines.append("".join(c for c in line.expandtabs(4) if c.isprintable())[:240])


def compare(root, observed):
    head = git(root,"rev-parse","--verify","HEAD").decode().strip()
    lines = ["Latest observed turn · file hints only", *[clean(n) for n in sorted(observed) or ["Unavailable"]],
             "Checkout · HEAD "+head[:10]+" vs files on disk (shared edits possible)",
             "Excludes untracked files, submodules and index-only changes"]
    candidates = tracked_files(root, head)
    remaining = 32*1024*1024
    deadline = time.monotonic()+1.2
    skipped = changed = 0
    for name in sorted(candidates, key=lambda n: n not in observed):
        if time.monotonic() > deadline or len(lines) > 500 or remaining <= 0:
            lines.append("Truncated · inspect the checkout for remaining files")
            break
        path = root/name
        sha, size, mode = candidates[name]
        if size > MAX_FILE or not path.is_relative_to(root):
            skipped += 1
            continue
        try:
            raw, disk_mode = read_regular(path)
        except (OSError, ValueError, RuntimeError):
            skipped += 1
            continue
        remaining -= len(raw or b"")
        same = matches_blob(raw, sha)
        if same and mode == disk_mode:
            continue
        changed += 1
        lines.append(("Turn file · " if name in observed else "Checkout · ")+clean(name))
        if mode != disk_mode:
            lines.append(f"Mode {mode or 'absent'} → {disk_mode or 'deleted'}")
        if not same:
            render_delta(git(root, "cat-file", "blob", sha) if sha else b"", raw, lines)
    lines.append(f"{changed} tracked files changed · {skipped} skipped")
    return "\n".join(lines)
