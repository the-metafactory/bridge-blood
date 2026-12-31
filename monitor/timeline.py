"""Private, bounded observation log. No prompts, replies, subjects or titles."""
from pathlib import Path
import re
import subprocess
import time

import policy
from storage import lock, read, save

FILE = "timeline.json"
CONFIG = "projects.json"
MAX_EVENTS = 2000


def config():
    return read(CONFIG, {"repos": [], "edges": []})


def git(path, *args):
    if not Path(path).is_absolute() or str(Path(path).resolve()) != path or not (Path(path)/".git").exists():
        raise ValueError("Expected a physical Git worktree root")
    return subprocess.check_output(
        ["/usr/bin/git", "--no-pager", "-c", "log.showSignature=false", *args], cwd=path,
        env=dict(PATH="/usr/bin:/bin", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL="/dev/null",
                 GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", GIT_NO_REPLACE_OBJECTS="1"),
        text=True, stderr=subprocess.DEVNULL, timeout=1).splitlines()


def commits(path):
    if git(path, "rev-parse", "--show-toplevel") != [path]:
        raise ValueError("Expected an exact checkout root")
    return [sha for sha in git(path, "log", "-20", "--format=%H", "HEAD", "--")
            if re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", sha)]


def prerequisites(edges, project):
    seen = set()
    todo = [project]
    while todo:
        current = todo.pop()
        for target, dependency in edges:
            if target == current and dependency not in seen:
                seen.add(dependency)
                todo.append(dependency)
    return seen


def configure(args):
    project = args.project
    dependency = getattr(args, "dependency", "")
    for name in [project, dependency] if dependency else [project]:
        if not name or policy.clean(name, 512) != name:
            raise ValueError("Use exact printable project names up to 512 characters")
    with lock("projects.lock"):
        data = config()
        if args.command == "track":
            commits(project)
            if project not in data["repos"]:
                data["repos"].append(project)
        elif args.command == "untrack":
            data["repos"] = [p for p in data["repos"] if p != project]
        else:
            edge = [project, dependency]
            if args.command == "depends":
                if not dependency or dependency == project or project in prerequisites(data["edges"], dependency):
                    raise ValueError("Expected an acyclic dependency")
                if edge not in data["edges"]:
                    data["edges"].append(edge)
            elif edge in data["edges"]:
                data["edges"].remove(edge)
        if len(data["repos"]) > 16 or len(data["edges"]) > 128:
            raise ValueError("Tracking limit reached")
        save(CONFIG, data)


def observations(sample, now):
    for src in sample["sources"]:
        source = src["source"]
        if source == "soma" or src["coverage"] == "unavailable":
            continue
        for row in src["rows"]:
            if row["at"] > now*1000 or policy.unchecked(row):
                continue
            kind = policy.source_flow(row, now)
            if not kind and row["state"] not in ("working", "waiting"):
                continue
            key = policy.token(src["host"], source, row["id"], row["session"], row["attempt"])
            turn = row["at"] if kind in ("question", "failure", "finished", "decision") else 0
            yield key, row.get("project"), source, kind or row["state"], turn
    for record in sample["records"]:
        project = record.get("project")
        revision = record.get("revision", "")
        if project and re.fullmatch("[0-9a-f]{40}|[0-9a-f]{64}", revision):
            yield revision, project, "git", "commit", 0
        kind = policy.record_flow(record, now) or record["progress"]
        yield record["id"], project, record["kind"], kind, 0


def history():
    data = read(FILE, {"version": 1, "events": [], "seen": {}})
    # Accept the unversioned first build with the same event layout.
    if not isinstance(data, dict) or data.get("version", 1) != 1 or not isinstance(data.get("seen"), dict):
        raise ValueError("Unsupported project history format")
    events = data.get("events")
    if not isinstance(events, list) or any(not isinstance(e, list) or len(e) != 5 or
            type(e[0]) is not int or not all(isinstance(v, str) for v in e[1:]) for e in events):
        raise ValueError("Invalid project history")
    data["version"] = 1
    return data


def append(events, now, missing=None):
    with lock("timeline.lock"):
        data = history()
        seen = data["seen"]
        for key, project, source, kind, turn in events:
            project = policy.clean(project or "Unassigned", 512)
            token = policy.token(key, project, source)
            signature = policy.token(kind, turn)
            if seen.pop(token, None) != signature:
                data["events"].append([now, project, source, kind, key[:12]])
            seen[token] = signature
        data["events"] = data["events"][-MAX_EVENTS:]
        data["seen"] = dict(list(seen.items())[-8000:])
        if missing is not None:
            data.update(missing=missing, sampled=now)
        save(FILE, data)


def capture(sample, now):
    events = list(observations(sample, now))
    missing = []
    start = time.monotonic()
    for path in config()["repos"]:
        try:
            if time.monotonic()-start >= 3:
                missing.append(path)
                continue
            events.extend((sha, path, "git", "commit", 0) for sha in reversed(commits(path)))
        except (ValueError, OSError, subprocess.SubprocessError):
            missing.append(path)
    append(events, now, missing)


def action(item, request, now):
    append([(request["nonce"], item["link"].get("project"), "inbox",
             request["action"] + " " + item["kind"], 0)], now)


def best_effort(operation, *args):
    try:
        operation(*args)
    except (ValueError, OSError, KeyError, TypeError, AttributeError, RuntimeError, subprocess.SubprocessError):
        # A damaged optional journal must never suppress or repeat an alert.
        pass


def show(data, project):
    events = [e for e in data.get("events", []) if not project or e[1] == project]
    print(len(events), "observations · newest first · Zurich")
    for at, name, source, kind, ref in reversed(events):
        print(policy.local(at).strftime("%Y-%m-%d %H:%M"), "·", name, "·", source, kind, ref)
