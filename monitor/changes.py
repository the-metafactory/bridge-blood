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
    return subprocess.check_output(["/usr/bin/git","--no-pager",*args],cwd=root,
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


def compare(root, observed):
    head = git(root,"rev-parse","--verify","HEAD").decode().strip()
    lines = ["Latest observed turn · file hints only", *[clean(n) for n in sorted(observed) or ["Unavailable"]],
             "Checkout · HEAD "+head[:10]+" vs files on disk (shared edits possible)",
             "Excludes untracked files, submodules and index-only changes"]
    listing = git(root,"ls-tree","-rzl",head)
    candidates = {}
    for entry in listing.split(b"\0"):
        if entry:
            meta, name = entry.split(b"\t",1)
            mode, kind, sha, size = meta.split()
            if mode.startswith(b"100"):
                candidates[os.fsdecode(name)] = (sha.decode(),int(size))
    # Hash raw bytes locally. No checkout, textconv, external diff or clean filter.
    for entry in git(root,"ls-files","--cached","-z").split(b"\0"):
        if entry:
            candidates.setdefault(os.fsdecode(entry),("",0))
    remaining = 32*1024*1024
    deadline = time.monotonic()+1.2
    skipped = changed = 0
    for name in sorted(candidates,key=lambda n:n not in observed):
        if time.monotonic()>deadline or len(lines)>500 or remaining<=0:
            lines.append("Truncated · inspect the checkout for remaining files")
            break
        path = root/name
        sha, size = candidates[name]
        if size>256000 or not path.is_relative_to(root) or ".." in path.parts or path.resolve()!=path:
            skipped += 1
            continue
        try:
            fd = os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        except FileNotFoundError:
            raw = None
        except OSError:
            skipped += 1
            continue
        else:
            with os.fdopen(fd,"rb") as file:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    skipped += 1
                    continue
                raw = file.read(256001)
            remaining -= len(raw)
            if len(raw)>256000:
                skipped += 1
                continue
            digest = hashlib.new("sha1" if len(sha)==40 else "sha256")
            digest.update(b"blob %d\0"%len(raw))
            digest.update(raw)
            if digest.hexdigest()==sha:
                continue
        if raw is None and not sha:
            continue
        changed += 1
        lines.append(("Turn file · " if name in observed else "Checkout · ")+clean(name))
        before = git(root,"cat-file","blob",sha) if sha else b""
        if b"\0" in before or b"\0" in (raw or b""):
            lines.append("Binary change")
            continue
        delta = difflib.unified_diff(before.decode(errors="replace").splitlines(keepends=True),
                  (raw or b"").decode(errors="replace").splitlines(keepends=True),"HEAD","deleted" if raw is None else "disk",n=2)
        for line in delta:
            if len(lines)>500:
                lines.append("Diff truncated")
                break
            safe = clean(line,240)
            if safe == "[sensitive content hidden]":
                lines.append(safe)
            else:
                lines.append("".join(c for c in line.expandtabs(4) if c.isprintable())[:240])
    lines.append(f"{changed} tracked files changed · {skipped} skipped")
    return "\n".join(lines)
