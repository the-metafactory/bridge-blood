# Independent handoff review

[Bridge #10](https://github.com/the-metafactory/bridge/issues/10) asks whether one workspace can show who owns the next move during a failure. **Yes for the simulated review. Defer live dispatch.** This is a recommendation for operator review. No command, paid wake, release or reassignment is authorized here.

## One synthetic walkthrough

Run `./bridge_blood --demo` for triage. The P2 command below is a paper preview. Start the separate P3 simulation with `./bridge_blood handoff --demo reconnect`. No state transfers between these examples.

| Step | Owner | Evidence available | Next action |
| --- | --- | --- | --- |
| P1 · Triage | Operator | Atlas asks to publish on Mini. Twelve checks passed. Laptop coverage is partial. | Inspect the release decision and hold publication pending review. |
| P2 · Preview “Drain new Atlas claims on Mini” | Operator with Ivy | The index retry is active. Rex and Ranger identify the same attempt. The list alone cannot prove drain scope. | Resolve the exact Ranger map and check permission. Keep existing work running. Hold if broader than requested. A future execution must read back claim state before reporting success. |
| P3 · Queue | Mini | Mira is assigned to review code and tests on revision A. No open reviewer session. | Wait. Ask before a paid wake. |
| Issue and receive | Mini | An authorized session becomes available. Laptop acknowledges `review-01`. | Await explicit acceptance. Receipt alone leaves ownership unchanged. |
| Accept | Mira | Mira accepts the scope. Start count remains zero. | Wait for evidence of work before the 24-hour deadline. |
| Start | Mira | One start. Branch moved to B. The request stays pinned to A. | Track the original attempt. |
| Disconnect and replay | Mira | Laptop goes offline. The duplicate request ID leaves the count at one. | Mini tracks the gap. Wait for reconciliation and ask before reassignment. |
| Reconnect | Mira | The same reviewer and request are confirmed. | Collect the original result. |
| Complete | Mira | The report arrives at +25h after a timely start. No separate finish deadline. | Ivy checks revision, scope and independently validated links. |
| Verify | Mira owns the review. Operator owns release. | Both requested areas have evidence for A. | Decide separately whether to publish. |

Run `python3 scripts/check-handoff.py` after building. It compares the text and JSON histories against expected transitions. Three other scenarios probe the boundaries.

- **expired** keeps zero starts after acceptance and confirmed non-start at the deadline. Ask before a new request.
- **recovered** requires confirmation that the original reviewer never started after acceptance, current authorization and a valid start window. Resume the original request once. A crash alone proves nothing.
- **incomplete** leaves the missing tests unverified. Ivy offers to ask Mira for evidence and waits for operator approval.

## Delivery options for [Bridge #8](https://github.com/the-metafactory/bridge/issues/8)

| Option | Reusable evidence | Gap to close |
| --- | --- | --- |
| Myelin | Addressed subjects, signed envelopes and producer replay. | Reply inboxes are transient. The outbox permits duplicates and loss, and forwards request/reply unchanged. A publish acknowledgment cannot establish reviewer acceptance. |
| Cortex | Assignment and session records, worker operations and generation checks. | The most recent session can have ended. Worker status alone cannot establish a named reviewer's acceptance, pinned scope or independent evidence. |
| Dedicated mailbox | Could store a request and receipts across sleep, with a lightweight listener that checks eligibility before waking a model. | Requires durable storage, authentication, expiry, deduplication and a recovery owner. Its listener must never infer permission from message delivery. |

**Recommendation.** First prototype a recipient ledger beside the existing transport and assignment sources. Persist one logical request ID, target identity and generation, revision, scope and deadlines. Record receipt, acceptance, start and result separately. Require a single atomic start claim that blocks an older generation from starting after recovery. Retain evidence until independent verification. On timeout, Mini reconciles with the assigned reviewer. Allow at most one automatic resend after authoritative non-delivery and fresh eligibility checks. Hold unknown outcomes. Recovering an accepted request requires independent proof of non-start.

**Unresolved case.** The reconnect example observes a running attempt. A reviewer could finish offline and exit before the next check. Test retrieval of a retained report after session exit so reconciliation can verify the result without waking the reviewer or launching a second attempt.

**Phase decisions.** Proceed with P1 read-only triage while displaying stale and missing coverage. Proceed with P2 previews only until exact targeting, authority and readback survive a changed generation and lost reply. Proceed with P3 simulation only until a crash-and-replay test against durable recipients proves one start across restarts. The demonstration keeps counters in memory and supplies synthetic validation facts. It cannot establish those live guarantees.

**Code references.** Bridge `demo.blood`, `decisions.blood`, `handoff.blood`, `review.blood`, `timing.blood`. Myelin `docs/architecture.md` (producer outbox), `src/transport/jetstream-base.ts`. Cortex `src/surface/mc/db/assignments.ts` and `src/surface/mc/desk/worker-handoff-store.ts`.
