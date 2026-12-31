"""Read-only intervention suggestions. The monitor owns sampling and alert policy."""

# Times are seconds since the incident opened. Silence and review expiry
# already passed their evidence-age thresholds before an incident was opened.
DAY = 86400
RECHECK_AFTER = 55
RULES = {
    "silent": (0, "Still quiet", "Inspect activity and any wait before deciding whether to resume"),
    "overdue": (0, "Review still overdue", "Inspect the reviewer and report before requesting another review"),
    "uncertain": (3600, "Unconfirmed for", "Check the receipt and queue before sending anything again"),
    "question": (DAY, "Question open", "Read the latest turn and answer the outstanding question"),
    "decision": (DAY, "Decision open", "Inspect the current blocker and decide what should proceed"),
    "notice": (DAY, "Notice open", "Check the worker and its owner before choosing a recovery action"),
    "failure": (DAY, "Failure open", "Inspect failure evidence and check for a replacement attempt before retrying"),
    "interrupted": (DAY, "Interruption open", "Inspect the stopped turn and decide whether to delegate the remaining work"),
    "ready": (DAY, "Review ready", "Verify the report against the current revision before accepting it"),
}


def observe(item, link, *, previous, now, allowed, stale_after):
    """Require consecutive observations of unchanged evidence, never a timer alone."""
    if not allowed or item["kind"] not in RULES:
        item.pop("watchSince", None)
        return
    if (not item["known"] or item.get("seen") != previous or not 0 < now-previous <= stale_after
            or item.get("link") != link):
        item["watchSince"] = now
    else:
        item.setdefault("watchSince", now)


def intervention(item, actionable):
    rule = RULES.get(item["kind"])
    if not actionable or not rule or "watchSince" not in item:
        return None
    age, reason, next_step = rule
    seen = item["seen"]
    if seen-item["opened"] < age or seen-item["watchSince"] < RECHECK_AFTER:
        return None
    if age:
        reason = f"{reason} {age // 3600}h"
    return reason, next_step
