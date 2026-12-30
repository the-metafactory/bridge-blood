# Proactive monitoring for Bridge in Blood

Original design · A16–A20 · 30 December 2026

This records the original proposal. See the [monitor guide](monitor.md) for shipped behavior, setup, differences and limitations.

## Operator experience

The Mini monitors work while the Bridge window is closed. Every newly confirmed unanswered question and failure gets an immediate macOS notification on the Mini and the paired laptop during **08:00–18:00 Europe/Zurich**. Both devices share one private inbox. The operator can acknowledge or snooze a specific alert from either Mac. Opening an alert shows its evidence in Bridge. It never answers the question or retries work.

| Zurich time | What happens |
|---|---|
| 07:50 | A worker asks a question. The Mini records it quietly. |
| 07:56 | The operator answers it elsewhere. Fresh evidence clears it before the morning check. |
| 08:00 | Bridge shows one catch-up for still-open overnight questions and failures. The answered question stays out. |
| 10:04 | A different worker asks a question. Both Macs show “Ivy · A worker has a question”. The inbox identifies the host, work and evidence. |
| 10:05 | Acknowledging on the laptop suppresses reminders on both Macs. The worker still appears under follow-ups until it progresses. |
| 10:20 | A new question from the same worker gets a new alert, even if the text is identical. |
| 18:00 | Notifications stop. Monitoring and inbox updates continue. |

**Proposed defaults** apply every calendar day, including weekends. The window includes 08:00 and excludes 18:00. Zurich time governs both devices even when traveling. Store timestamps in UTC and compute boundaries using Europe/Zurich calendar rules. Respect system notification permissions and Focus. No bypass, sound override or automatic fallback to other channels.

## Which changes deserve attention?

| Evidence | Route | What clears the condition |
|---|---|---|
| An eligible Rex turn has a positive pending-question flag | Immediate, whether or not work is blocked | Verified answer or progress, a superseding turn, or a fresh successful check explicitly clearing the flag |
| A validated Ranger attempt fails, a tracked project or review launch definitively fails, or a matched reply turn fails | Immediate, once per failure episode | Authoritative recovery, a superseding attempt, or operator archival of a terminal incident |
| A confirmed decision explicitly waiting on the operator, including merge approval | Immediate under the proposed blocker rule | Fresh evidence the decision is no longer pending |
| Review ready, overdue after 24 hours, or completed work | Digest and inbox | Verification, a superseding result or archival |
| No update for 30 minutes, uncertain delivery, legacy notice or partial source coverage | Digest with evidence and last successful check | Fresh decisive evidence |
| Routine progress, successful delivery, unchanged state | Silent | Update the existing record |

An unanswered question needs no second “blocked” classification. Cover every confirmed failure that an adapter can identify. A missing process, empty queue, stale reading, bad report or unreachable source alone cannot establish failure. Interrupted and cancelled work need explicit source semantics before classification. A worker can have both a question and a failure. Keep distinct evidence and group coincident banners by work. Collapse a generic decision into the question or failure that explains it.

## Ownership and boundaries

A dashboard timer stops with its window. Two independent monitors would each decide whether to notify, snooze and replay. Use **one Mini monitor and two presentation clients**. The Mini owns incident identity, policy, reminders and delivery history. The laptop only presents and returns operator actions. The existing dashboard and Ivy query the same inbox.

- **A16 · Collect.** Run a per-user Mini service under launchd with explicit enable, status, pause and disable. Require a confirmed Mini role. Take one non-overlapping sample every 60 seconds while awake and one on wake. Limit a cycle to 45 seconds and report timeouts per source. A second process must lose the single-writer lock. Demo and unconfirmed hosts never start collection. No wake guarantees during sleep or logout.
- **A17 · Decide.** Use typed source evidence and a deterministic transition function. Start in preview mode. On the first healthy sample, list open questions and current actionable failures in one catch-up. Historical completions and old closed failures never replay. Show why each event was routed or suppressed.
- **A18 · Present.** Add a signed macOS notification helper per user session and an opt-in laptop receiver. Start with generic banners, counts and an opaque deep link. Put sensitive details behind an authenticated Bridge view. Use fixed Ivy wording. No model call, pane capture or injection into an agent conversation.
- **A19 · Manage attention.** Expose acknowledgement, snooze, archive and bounded reminders. Persist deduplication and quiet hours before enabling any banners in A18. Acknowledgement is available from the first live release. Add the richer controls and reminder policy in A19.
- **A20 · Brief.** Build the 08:00 catch-up and a proposed 17:30 digest from the same records. Combine the morning digest and outstanding urgent items in one presentation. Skip empty digests. Summarize changes since the last successful digest with explicit coverage gaps. Include evidence-backed next actions in the inbox only. Honor existing suggestion deferrals. Any launch, reply or control still requires the existing approval flow.

A18 must already handle overnight catch-up. A20 adds scheduled summaries. Until A20, digest items appear quietly in the inbox.

## Evidence contract

Reuse the adapters in [sources.blood](../sources.blood), the grouping in [attention.blood](../attention.blood) and the tracking rules in [followups.blood](../followups.blood). Keep the monitor independent of filters, selection, paired prompts and display strings. The current follow-up query can advance local tracking records and checks only three pending replies. Extract a shared observation path. Keep the foreground budget and rotate the background cursor fairly over pending receipts, including older ones. Keep the existing private record writer and concurrency checks. The monitor alone writes monitoring state.

| Proposed module | Contract |
|---|---|
| monitor_sources.blood | collect(deadline, cursor) → Sample with per-source coverage and typed evidence |
| monitor_policy.blood | reconcile(previous, sample, policy, now) → next incidents and presentation intents |
| monitor_store.blood | commit(expectedRevision, changes) → new revision or conflict |
| monitor_feed.blood | read(device, cursor) → current permitted snapshot and pending presentations |
| monitor_actions.blood | apply(device, incidentId, version, action, actionId) → current state or stale |
| monitor_brief.blood | summarize(snapshot, interval) → digest with coverage and evidence references |

Each observation carries a stable host identity, source, subject, occurrence, condition, observation time, optional event time, evidence reference and quality. Preserve Ranger's validated attempt status and ownership as typed fields before formatting. Keep legacy notices separate. Extend the [question detector](questions.md) to return an opaque stable turn identifier alongside the flag where possible. Never ship question text to the monitor. An unknown detector result must be distinguishable from a negative one.

Use the source's stable attempt, thread and turn, or request ID for occurrence identity. When there is no turn ID, open one episode per verified pane and agent session on the first positive result and require a confirmed clear before another positive starts a new episode. This fallback can miss consecutive questions without a sampled clear. Expose that limitation. Source polling can also miss events that begin and end between samples. Durable event feeds with replay cursors are needed for exhaustive coverage. The Mini sees its local tracking records and configured Rex observations. A15 does not replicate laptop-local Ranger, Soma or delivery records. Show these gaps explicitly.

## Incident and delivery rules

1. Key each incident by host, source, stable subject, occurrence and condition. Assign an opaque ID and increasing revision. Repeated samples update evidence without generating another notification. Never key on titles, pane text, display order or poll time.
2. Keep condition (open, resolved or archived), attention (new, acknowledged or snoozed until a timestamp) and observation quality (confirmed or unknown) separate. A stale, missing or partial observation freezes the prior condition. Suppress fresh banners and reminders until revalidated. A missing row cannot prove resolution. Show the last good observation and its age.
3. Store the incident change and pending presentations in one atomic update before contacting either helper. Use a versioned private snapshot under the existing state root in a separate monitor directory, owner-only directory and files, bounded reads and no symlink traversal. Fail closed on corruption or concurrent writer conflict. Never reset silently and resend history. Retain closed incidents for 30 days by default and keep source watermarks beyond pruning.
4. Give each device one presentation ID per incident and reminder generation. Deduplicate at the receiver across restarts. A receipt means the helper accepted the request. It cannot prove the operator saw it. After an ambiguous crash, retain the inbox entry and show delivery unknown instead of blindly replaying a banner.
5. Acknowledge silences reminders for that occurrence. Snooze defaults to one hour and suppresses banners on both devices until expiry. Recheck before resurfacing. Only archived terminal failures leave the open list by operator action. Never equate acknowledgement with resolution. Reject stale actions against newer occurrences. Repeating an action ID returns its prior result.
6. Propose one reminder after 30 minutes of eligible, unacknowledged time. Pause that timer overnight, during snooze and while evidence is unknown. After the reminder, leave the item in the digest. Never escalate to another person. Coalesce simultaneous alerts into one banner with counts and retain each item separately. Revalidate immediately before dispatch and enforce quiet hours at both ends.

## Pairing and recovery

Use a dedicated restricted SSH connection initiated by the laptop to the Mini. Enroll each receiver explicitly on both Macs, verify the Mini host key independently, and bind a dedicated device key to a forced Bridge feed command with no shell, PTY or forwarding. Never reuse the interactive A15 control command. Scope the protocol to reading minimal alert metadata, returning delivery receipts and applying explicit inbox actions. Reject unknown commands, invalid IDs, oversized requests and revoked keys. No remote execution, worker controls or arbitrary file reads.

The laptop polls every 15 seconds while connected. The Mini helper reads the same feed locally. On reconnect, fetch current open state before presenting anything. Send one catch-up for outstanding eligible items, discard resolved or suppressed presentations and resume from the committed cursor. Show the last sync time when offline. Disable offline actions and new banners from cached data. An action on one Mac may race an already displayed banner on the other. Reconcile on the next sync. Revocation disables the receiver and invalidates its pending deliveries.

Default banners contain no repo names, paths, messages, reports or terminal text. Resolve deep links against the current incident and the authenticated session. If the source is unavailable, show the gap. Keep the notification feed separate from the approval channel. Update [BRIDGE.md](../BRIDGE.md) and [AGENTS.md](../AGENTS.md) at implementation time so only the opted-in service can present background alerts. Ivy retains its current restrictions.

## Rollout and acceptance

Proposed commands, unavailable today:

```sh
bridge_blood monitor preview --once
bridge_blood monitor enable
bridge_blood monitor status
bridge_blood inbox
bridge_blood inbox ack <incident-id>
bridge_blood inbox snooze <incident-id> 1h
bridge_blood monitor disable
```

Preview uses fixtures or a read-only sample and never writes tracking state, starts a service or emits a banner. Enable collection separately from presentation. Disable cancels pending presentations and stops collection without removing the inbox. Re-enable from a fresh baseline. Surface permission denial, stale heartbeat, pairing status, source gaps and the last successful sample in status. If the Mini is unavailable, a disconnected laptop can only report lost contact.

| Gate | Required demonstration |
|---|---|
| A16 | Close Bridge, restart the service, race two collectors and corrupt a test snapshot. Verify one writer, visible errors and no worker mutations. |
| A17 | Replay a question 100 times, then a new turn, a validated failure, a stale warning and a coverage gap. Expect one incident per real occurrence, no false failure and no false clearance. |
| A18 | Use two test Macs. Verify both receive one generic banner, even without a dashboard. Deny permission, disconnect, resolve an item, reconnect, revoke a key and attempt a worker command. Verify no replay or control access. |
| A19 | Race acknowledgement with delivery. Test restart, snooze, one reminder, midnight, 07:59, 08:00, 17:59, 18:00 and both Zurich daylight-saving transitions with a fake clock. |
| A20 | Compare a digest with its evidence, suppress empty or duplicate summaries, preserve deferred suggestions and report missing hosts. No summary triggers work. |

Begin with A16 and A17 in preview. Compare a working day's decisions with the operator's actual follow-ups before enabling presentation. Roll back by disabling the service and receiver. Existing manual follow-ups and remote controls must continue to work independently.
