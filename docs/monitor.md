# Monitor and inbox

The Mini samples workload metadata about once a minute while awake and logged in. You can close Bridge. A user LaunchAgent polls for work every 15 seconds, skips overlapping runs and collects at most once per minute under normal conditions. Open **i** from the live list on either Mac. The dashboard checks its local inbox every three seconds. New items never move the cursor or approve an operation. Press **r** to reload the inbox, **j/k** to select, **a** to acknowledge, **z** to snooze for an hour or **A** to archive a failure, interruption, completion or any item marked unknown. Press **b** to return.

Press **Enter** to open the selected alert without acknowledging it. Questions and worker alerts open task details. Use **a** there to answer questions, **o** to open a verified Rex pane or **e** for evidence. **b** returns to the same inbox item. Bridge rechecks the task first, even when it is hidden by your filters. If the turn, attempt or alert changed, refresh the inbox instead of acting on a different task.

Review alerts open the report when available. Other tracked work opens its individual receipt. A coverage warning opens the relevant source reading. On the paired laptop, alerts for laptop Rex panes carry the pane and turn identifiers needed to resolve them locally. With optional workspace access, Enter on a Mini alert opens that exact item on the Mini. Press **b** from the destination or **q** to return to the laptop. The restricted notification key cannot start a workspace.

Press **t** to switch between all alerts and those needing action. Blockers lead, then checks, partial coverage, completions and acknowledged, snoozed or unconfirmed items. Related items are numbered within a group. Each keeps its own acknowledgement. A missing source leaves an alert unconfirmed. A unique, newer Ranger attempt with fresh status for the same host, repository and node retires the old attempt.

The Mini holds the evidence. Match the short # reference across devices. Laptop labels omit titles, paths and worker text. An acknowledgement or snooze applies to that occurrence on both Macs. A new turn can alert again. Check **u** for follow-ups and inspect the target before replying. Neither the service nor a notification executes a worker action.

## Daily briefing

Press **B** in the inbox, or run `bridge_blood inbox --daily`, to read the last scheduled snapshot. **j/k** scroll and **b** returns to the inbox. The morning plan puts open questions and decisions first, then failures and other checks. The evening summary shows remaining priorities and project activity. Use the short # references to find the corresponding alerts. The first eight priorities and up to 32 groups are shown.

The first reading from 08:00 until 17:30 generates the morning plan. The first from 17:30 until 18:00 generates the evening summary. All times use Europe/Zurich. When the next window opens, the old snapshot keeps its timestamp and shows a warning until a new snapshot arrives. The monitor never backfills missed snapshots. An upgraded installation starts at its next scheduled window.

Counts cover observed working and waiting rows, known unmuted priorities, and completion notices first seen since yesterday at 17:30 for the plan or since midnight for the summary. A completion notice can describe a finished turn. It does not prove the project is complete. The laptop receives anonymous group numbers specific to that snapshot. Names, paths and task text stay on the Mini. Both surfaces read the local cache and show a warning if monitoring is stale. Always recheck the current inbox before acting.

## Alert policy

- Every confirmed question, explicit operator decision and validated failure enters the inbox immediately on observation. Only urgent items produce immediate banners. The native helper combines simultaneous events and shows counts. Opening a banner shows the current inbox.
- Banners are eligible every day from 08:00 inclusive to 18:00 exclusive in Europe/Zurich. The inbox remains available overnight. The morning briefing includes unresolved overnight items. A second briefing is scheduled at 17:30. The first available sample in each interval builds the briefing. Empty briefings stay silent.
- After 30 minutes of confirmed, unsnoozed daytime observations, one reminder is eligible. Gaps, sleep and quiet hours pause the timer. Reviews ready or overdue, a worker quiet for 30 minutes, interrupted turns, completed work and coverage gaps appear in the inbox and scheduled summaries. Routine progress is silent. Completion entries expire after one day. Closed incidents are retained for 30 days, with deduplication markers retained separately.
- Each item includes a suggested next check. Project ideas, deferred suggestions, reply text and model-generated recommendations stay out of automated alerts. No model or external messaging service is called.
- Polling can miss work that starts and ends between samples. A stale source cannot clear an incident. Old Rex detectors can confirm positives but cannot prove negatives. When a complete reading no longer lists a pane or task, its question, decision, notice, silence or detector gap closes. Failures and completions stay. A missing pane in a partial or unavailable reading leaves the item unknown. Archive it to clear it. A closed question, decision, notice, silence or detector gap alerts again if the same evidence returns. An archived failure, interruption or completion does not. Verified Rex turn timestamps distinguish occurrences. Ranger needs versioned attempt evidence for urgent failures. The Mini sees its own tracking records, local sources and optionally a registered laptop Rex host. Laptop-only Ranger, Soma and local tracking records are outside that scope.

## Proactive follow-up

The Mini checks open incidents during its normal sampling cycle. Two observations at least 55 seconds apart must agree on the same incident and evidence. A missing observation, outage, stale gap or changed evidence restarts the check. The check looks for these patterns.

- A worker still quiet after 30 minutes or a review still overdue after a day.
- A delivery still unconfirmed an hour after the alert opened.
- Questions, decisions, notices, failures, interruptions and ready reports still open a day after detection.

Press **i**, then **t**. Blockers keep their priority and other follow-ups appear before ordinary checks. Look for the reason and suggested next step on the selected line. **Enter** opens the evidence for your decision. The same guidance appears in `bridge_blood inbox` and `inbox --json` exposes `followUp` and `next` on each row.

Follow-up suggestions never contact a worker, change the alert reference, override acknowledgement or snooze, or add notification requests. The inbox remains available during quiet hours. A recommendation asks you to investigate. Silence alone does not prove a failed worker.

## Mini setup

Use a trusted checkout with the built executable and its sibling `monitor/` directory. The companion uses the standard library of macOS /usr/bin/python3 (3.9 or later). Install Apple Command Line Tools for Swift and Python. Install the [Rex detector](questions.md) on both hosts. Preview samples without advancing tracking or sending alerts.

```sh
./bridge_blood monitor preview --once
BRIDGE_LOCAL_ROLE=mini BRIDGE_LAPTOP_REX=registered-label ./bridge_blood monitor enable
./bridge_blood monitor notifications on
./bridge_blood monitor status
./bridge_blood inbox
./bridge_blood inbox --brief
./bridge_blood inbox --json
```

Omit BRIDGE_LAPTOP_REX for local-only monitoring. Use the registered Rex label, which may differ from the SSH hostname. Keep the checkout at this path. Enabling installs the per-user job `org.metafactory.bridge-blood.monitor`. The native helper is built locally and ad hoc signed. Choose **Allow** for Bridge Ivy in macOS Notifications on each device. Focus and notification settings still apply. An unknown delivery receipt does not prove a banner appeared. The service avoids automatically retrying an ambiguous submission.

For command-line actions, copy the full versioned reference printed by `inbox` into REF.

```sh
./bridge_blood inbox ack "$REF"
./bridge_blood inbox snooze "$REF"
./bridge_blood inbox archive "$REF"
```

## Pair a laptop

Install the matching executable and companion directory on the laptop. Use the same account name and standard state location on both hosts. Verify the Mini's SSH host key independently and use a resolvable hostname. The receiver ignores SSH aliases and user SSH configuration, requires strict verification and uses only its dedicated key.

1. On the laptop run `./bridge_blood monitor device-key`. Only transfer the printed public key.
2. On the Mini generate a device ID using `uuidgen | tr -d '-' | tr 'A-F' 'a-f'`. Run `./bridge_blood monitor enroll "$DEVICE"` with that ID. In the Mini account's authorized_keys, append one restricted line in the following form. Substitute the trusted absolute path, actual device ID and public key. Never give the receiver an unrestricted login.

   ```text
   restrict,command="/usr/bin/python3 -I /absolute/path/to/monitor/bridge.py monitor feed DEVICE" ssh-ed25519 PUBLIC_KEY BridgeReceiver
   ```

3. On the laptop run `./bridge_blood monitor receive mini-hostname.local`, then `./bridge_blood monitor notifications on`. Check status and the inbox on both devices. The laptop retrieves a redacted current snapshot and can submit explicit inbox actions. On disconnect its cached view ages and actions cannot complete. A banner already in flight can race an acknowledgement.
4. Revoke with `./bridge_blood monitor revoke "$DEVICE"` on the Mini and remove the corresponding restricted public key line. Disable the receiver on the laptop. A revoked device cannot fetch or change the inbox.

## Act on a selected inbox item

Press one uppercase key in the live inbox. Opening a proposal leaves the item unacknowledged. Bridge rechecks the alert reference when you approve. Each action also uses the relevant worker, turn or repository checks.

| Key | Available for | Approval |
| --- | --- | --- |
| **Q** | A verified unanswered Rex question | Edit the answer in the existing reply editor and review the recipient before sending. |
| **R** | A failed or parked Ranger implementation worker with a resumable technical reason | Check the generation and hold status, then type the requested clearance and resume words. A held or already queued worker is ineligible. |
| **V** | A local Rex turn at a Git checkout root, or a tracked project or review record | Check the path and full commit. Press **y** to launch a read-only Codex review or **b** to cancel. |
| **F** | The same local targets as **V** | Enter a short follow-up for a new read-only Codex session, press **Enter** to preview, then **y** to launch. **Esc** cancels. |

Keep follow-ups to one line of at most 240 characters. Avoid secrets. The task goes to Codex as a visible process argument. Bridge never copies a task title, worker output or report text into the assignment. Reviews and assignments can incur model charges. A session receipt confirms launch only. Check **u** and Rex for progress before trying again.

Clear conflicting pins and finish any saved reply first. For a tracked record the recorded commit must still be HEAD. For a remote item, open the task on its owner with **Enter**. Use the owner's local inbox for new review and delegation requests. The restricted laptop key does not grant project launch access.

## Optional access to Mini work

This grants interactive Bridge access, including normal operator actions for the opened work. Only install it on a trusted laptop. Use a separate key from the receiver. Verify the Mini's Rex host UUID locally with `rex whoami --json` and use the enrolled device ID above.

1. On the receiver run `bridge_blood monitor workspace-key <rex-host-uuid>`. Transfer only the public output.
2. Append the following single line to the Mini's authorized_keys, replacing all placeholders. Keep the original receiver line unchanged.

```text
restrict,pty,command="/usr/bin/python3 -I /absolute/path/monitor/bridge.py monitor accept DEVICE UUID" ssh-ed25519 PUBLIC_KEY BridgeWorkspace
```

3. Open a Mini item from the laptop inbox. The Mini checks enrollment, freshness, current reference and Rex identity. SSH uses the paired host and strict known-host verification. A changed task or stale reference fails closed. Remove the workspace key line to withdraw workspace access. Device revocation blocks new sessions for both keys. End existing sessions separately.

## Operation and recovery

Use `monitor pause`, `monitor resume`, `monitor notifications off` or `monitor disable` on the relevant device. Disable unloads the job and retains the private ledger. Re-enable with the original enable or receive command. Local state lives under `$XDG_STATE_HOME/bridge-blood/monitor` or `~/.local/state/bridge-blood/monitor`. Protect this directory and backups. Never copy a receiver private key into a repository.

Check `monitor status` for the last sync, pairing, presentation result and source coverage. Time values are Unix seconds. If state is corrupt, stop the job and recover the ledger from a trusted backup. The service refuses to silently replace missing or damaged initialized state. If a helper fails to start, verify the install path and notification permissions. A terminal view older than 150 seconds warns that monitoring is stale.

Run `/usr/bin/python3 -B scripts/check-monitor.py` after building for isolated policy, replay, privacy, receiver and interactive checks. They never send real notifications.

## Reliability diagnostics

Use `bridge_blood monitor status` on the Mini. Each Rex source reports inventory completeness separately from missing foreground processes, missing program reports and unchecked eligible turns. The collector retries partial Rex probes once within its time budget. It retains verified reports and never combines different turn timestamps, sessions, PIDs or servers to prove a question check. Missing upstream evidence remains visible. Basic Ranger cards and Soma history cannot verify current worker outcomes.

Two complete inventories at least 55 seconds apart must both lose a previously working or blocked Rex process before a nonurgent disconnection check appears. A source outage, a missing process probe, a server change or a stale sampling interval interrupts confirmation. Enter opens coverage for the host. This check means the process left the foreground or its pane disappeared. It does not assert failure. A matching current report clears the check. Watches age out after a day without active evidence.

Only observed work gets a 30-minute silence check. A fresh Ranger card can report that an attempt is still running even when its last activity is old. External waits do not trigger a stall or operator decision. Explicit failures still take priority.

On each Mac, `lastNotificationAttempt` and `lastDeliveryConfirmed` are Unix seconds, or zero without evidence. After macOS accepts an alert, Bridge Ivy checks Notification Center for that exact request for up to two seconds. A confirmed delivery does not mean you saw a banner. Acceptance alone is ambiguous and does not trigger automatic replay. After upgrading an existing helper, use `bridge_blood monitor notifications on` to rebuild it on each opted-in Mac. This checks authorization without sending a test alert. Only macOS can grant permission.
