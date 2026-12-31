"""Advisory evidence only. Never dispatch, resume, acknowledge or repeat a turn."""
from datetime import datetime
import time


def resources(rows, result, now=None):
    now = time.time() if now is None else now
    windows = {}
    interrupted = False
    for row in rows:
        if row is None:
            windows, interrupted = {}, False
            continue
        p = row.get("payload")
        if not isinstance(p,dict):
            continue
        kind = p.get("type")
        if kind in ("turn_aborted","task_started","task_complete"):
            interrupted = kind=="turn_aborted"
        limits = p.get("rate_limits")
        if kind=="token_count" and isinstance(limits,dict):
            windows = limits
    parts = []
    if interrupted:
        parts.append("Interrupted · u check pending replies before resuming in Rex")
    for name in ("primary","secondary"):
        window = windows.get(name)
        if not isinstance(window,dict):
            continue
        used = window.get("used_percent")
        if not isinstance(used,(float,int)) or not 0<=used<=100:
            continue
        until = window.get("resets_at")
        if isinstance(until,(float,int)) and 0 < until <= now:
            continue
        label = ("Usage limit · wait" if used==100 else f"{name} usage {used:g}%")
        if isinstance(until,(float,int)) and now < until < 32503680000:
            label += " · resets "+datetime.fromtimestamp(until).strftime("%d %b %H:%M")
        parts.append(label)
    current = result.get("resources","")
    if current:
        parts.append(current)
        if current.startswith("Context ") and current[8:].rstrip("%").isdigit() and int(current[8:-1])>=85:
            parts.append("High context · save a handoff")
    return " · ".join(parts)
