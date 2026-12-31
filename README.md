# Bridge in Blood

A native terminal workspace for seeing which agent sessions need a decision, what is ready for review and where the evidence came from. This is an experimental sibling of [the-metafactory/bridge](https://github.com/the-metafactory/bridge), based on local revision `65a0705`. The executable runs without Bun or Node.

## Session desk

Run `bridge_blood` in a terminal, or `bridge_blood desk --demo` to try it with synthetic work. **W** switches between the desk and classic list. `bridge_blood start` opens the classic list directly. Paired live launches open the desk. At 73 columns or wider the queue sits alongside the selected conversation. Narrow terminals show one conversation at a time.

The header counts visible work across projects. The project strip puts pending decisions first and shows the highest-priority activity for each project that fits. **P** opens the full project view. In the session list, the first line shows status, project and agent as space allows. The second shows the reported task, falling back to the Rex label or available details. The selected task and pending questions stay above the conversation as you scroll.

| Key | Action |
|---|---|
| **j/k**, arrows | Select a row. The right pane reads up to 100 recent lines from a verified Codex or Claude terminal. |
| **K/J**, **G** | Scroll back or forward, then return to live updates. The selected pane is sampled every two seconds while browsing. Inventory refreshes roughly every 20 seconds. Scrollback and editing pause automatic updates. |
| **Enter** | Follow the footer to open details, resume a saved answer, or draft a reply to a detected question. Enter advances through the questions, then presents the exact outgoing message. On the local Codex queue preview press Enter again to approve once. **b** cancels the preview. |
| **Tab**, **v** | Insert a rule-based suggestion into an empty answer, or request an editable draft from [paired Ivy](docs/drafts.md) with **v**. Ask Ivy to handle the pending request in its pane. |
| **Esc**, **Ctrl-X** | Keep an unfinished answer in memory, or review a discard. **Ctrl-U** clears the current answer. |
| **n**, **z** | Next pending item, or park/restore the row for this visit. Parking affects navigation only. |
| **o**, **e** | Switch to native Rex when the client can be verified, or see the picker route. **Cmd+Shift+B** returns with the optional Rex action installed. **e** opens details. |
| **N**, **R**, **X** | Create a local shell, rename a local session or close the entire session. Review the target before **y**. Closing also requires typing **CLOSE**. For Codex assignments use **P** then **N**. |

A verified queue receipt advances to the next item. It does not prove that the agent read your answer. Uncertain attempts stay on the same target. For Claude, remote agents, free-form prompts and unavailable Codex bindings use **o** for native interaction. Bridge never injects raw keystrokes into an unattended terminal. The classic shortcuts below apply to the list reached with **W**.

## Keyboard help

Press **?** to see commands for the current pane. Use **←/→** or **h/l** to browse other panes and **↑/↓** or **k/j** to scroll. Press **?**, **Esc**, **b** or **q** to close help. While typing a search, reply or assignment, use **Ctrl-G** for help so **?** stays available as punctuation.

## Operations

* **H** on the live list opens monitor health. Check coverage, last ready times, notification permission and the last build reported by each paired Mac. Use **r** to refresh or run `bridge_blood monitor health`. Unknown means a peer has yet to advertise a comparable build. After an unavailable source, sampling retries at 15, 30 and then 55 seconds, subject to the service tick.
* **C** in task details reads up to 100 recent nonempty lines from a verified Rex pane (16 KiB, 320 bytes per line). Use **[** and **]** to browse lines containing a question mark, **C** to return to the text and **r** to reload. **a** opens the existing reply workflow for current pending questions. Historical lines never become reply targets. Codex queueing still needs confirmation. Claude replies use manual handoff.
* **P** opens projects. Select a live local Rex checkout at its Git root and press **N** to enter an objective. **Tab** switches between a read-only Codex analyst and a workspace-write Codex implementer with approvals on request. Objectives are visible in process arguments. **Enter** previews the assignment. **V** instead proposes a read-only review of HEAD. Check the checkout, commit and permissions before **y**. Press **b** to cancel the preview. Use **r** in projects to compare activity and inspect launch records or reviews. A launch receipt only confirms session creation.

## Development timeline and Ivy

On the Mini, press **T** on the work list for the timeline or **I** for Ivy’s priorities. From **P**, the same keys focus on the selected project. **r** refreshes and **b** returns. The [monitor](docs/monitor.md) must be enabled to collect observations.

The private timeline retains the last 2,000 observations, newest first. Times are when Bridge observed a change. It records task states, questions, decisions, failures, completions, inbox actions, review and reply progress and commit IDs from tracked jobs. It omits conversations, objectives and commit messages. Repeated identical observations are suppressed. Events between samples can be missed.

Ivy ranks current unmuted blockers before other checks. Within those groups it considers downstream projects, event type, observations over seven days and age. It explains the next step and takes no actions. Stale monitoring suspends recommendations. Project views include prerequisite checks. Dependencies use exact project names or paths from **P**. Configure them on the Mini, for example with the following commands.

```sh
bridge_blood monitor track /absolute/path/to/app
bridge_blood monitor depends /absolute/path/to/app /absolute/path/to/library
bridge_blood monitor timeline --project /absolute/path/to/app
bridge_blood monitor ivy
```

`track` opts an exact Git root into sampling its latest 20 commit IDs. `untrack` stops future reads. `undepend` removes an edge using the same argument order. The monitor accepts up to 16 roots and 128 acyclic edges. Existing history remains local in the monitor state directory. The laptop feed receives no project history or dependency graph.

## Alerts and shared inbox

Press **i** on the live list to open the inbox. Select with **j/k** and press **Enter** to open the task, review, receipt or source details. Press **b** to return to the same alert. In the inbox, acknowledge with **a**, snooze one hour with **z**, archive a terminal result with **A**, refresh with **r** and return with **b**. The alert line updates without moving your selection. Acknowledging never answers a worker.

The optional [Mini monitor and paired laptop receiver](docs/monitor.md) continue when you close Bridge. They use macOS Python 3.9+ and a small signed Swift notification app. The existing non-monitor commands still run in Blood. Notifications require opt-in and macOS permission. See the [design rationale](docs/proactive-monitoring.md).

Press **t** in the inbox to focus on actionable items. Mini tasks can open from the laptop with [separate workspace access](docs/monitor.md#optional-access-to-mini-work).

## Project cockpit

Press **P** from the live list on either Mac. Projects with pending decisions appear first. Select with **j/k**, then **Enter** to see agents, recent work and tracked reviews. Press **Enter** again for details, **b** to step back or **r** to refresh. List filters stay in place. The cockpit uses the reported working directory or project and groups missing associations under Unassigned. Remote directories stay separate. A subdirectory can appear separately from its repository root.

Press **i** on a project or one of its rows to read the project brief. It explains the suggested next check and separates work waiting for you from reported blockers. A failed job requiring your decision can count in both. A basic Ranger notice calls for an ownership check. Missing or cached evidence cannot establish a blocker.

Press **r** while in projects to compare the next reading with the previous one. The brief lists new and updated items matched by work or tracking ID within each project. Missing items have unknown outcomes. Leaving projects clears the comparison. The brief reads local evidence and sends no commands to workers.

## Try a simulated workspace

The package pins [Blood v0.0.28](https://github.com/anomalyco/blood/releases/tag/v0.0.28), a pre-alpha toolchain. Install the archive for your host, keep `blood` beside its bundled `std-store` and put its directory on `PATH`. Run these commands from the checkout root. The current target is macOS with a Unix terminal.

```sh
blood --version
blood test
blood check
blood lint
blood build -o bridge_blood
./bridge_blood --demo --once
./bridge_blood --demo
```

The demo uses synthetic Mini and Laptop observations. Try **Enter** to inspect the first decision, **e** for evidence, **b** twice to return to the list, **j** to highlight a Laptop review and **d** to simulate a disconnect. Cached evidence stays visible without a live pane target. Press **d** again to reconnect.

Press **c** to ask “Can I close the laptop?” In the demo, sleep could interrupt the keyboard audit. The search index and release notes run on the Mini. Press **d** on this page to disconnect. The audit moves to **Unknown**. Press **d** again to reconnect, then **b** to return to the list. Use **j/k** to scroll on a narrow display.

## Read live local metadata

```sh
./bridge_blood --once
./bridge_blood
```

A noninteractive invocation also prints one snapshot. Keep snapshots and query results private. They can contain task titles, locations and other metadata. Interactive live mode refreshes the list about once a minute. Press **s** to check coverage.

- **Rex** uses the local `rex` CLI to read terminal locations, foreground processes and program reports. A turn can end with an unanswered question.
- **Ranger** reads the dashboard at `http://127.0.0.1:7311/api/state` through the system curl. An unresolved notice can describe an older operator hold. Verify the latest ruling before acting.
- **Soma** reads `$SOMA_HOME/memory/STATE/work.json`, defaulting to `~/.soma/memory/STATE/work.json`. An ended session alone proves no task outcome.

Missing sources limit coverage. Counts describe observed rows, and multiple rows may refer to the same task. Only an explicit work identity links observations across sources. By default, live mode reads one machine.

## Control a local Ranger task

Highlight a Ranger row and press **e** on the desk or **Enter** on the classic list. Use an uppercase key in task details. Review the exact map and, for a worker, its node and generation. Press **Esc** to cancel. Each approval expires after 60 seconds. Press **b** after the result to refresh the list.

| Key | Scope | Approval |
| --- | --- | --- |
| **D** | Block new claims on one headless map or reopen it. The preview shows active workers, queued resumes and pending merges when available. | Type `drain` or `reopen` as shown, then Enter. |
| **R** | Resume a parked or failed implementation task on an open headless map. | After independently checking that the technical blocker has cleared, type `cleared` and press Enter. Confirm there is no operator hold with `resume` and Enter. |
| **X** | Stop one active worker generation and its process group. Unsaved progress can be lost. | Type `stop` and press Enter. |

In a live pair you can ask Ivy to **pause this project**, **resume this worker** or **stop this worker**. The proposal opens in Bridge. Only you can approve it. A pause uses the pinned task if present, otherwise the highlight. To resume or stop a worker, highlight the pinned task or release a conflicting pin with **p**.

Ivy passes the exact key from `selected` to `request-pause`, `request-resume` or `request-stop`. Worker proposals return the map, node and generation. The reply `awaiting-operator` means Bridge has displayed a request. The paired channel cannot submit a confirmation.

The controls use the local Ranger installation described below. An exact Ranger observation is required. Bridge never derives a worker from a terminal title. The operator must check external holds and blocker clearance. If Ranger does not report hold status, Bridge shows it as unknown. Cancel unless you can verify the latest operator decision. Ranger reports the original reason and cannot certify that an external issue has been resolved. Bridge limits resumes to host load, transient errors, failed probes and substrate limits. It refuses unknown reasons, conflicting identities, existing queues, pauses and known holds. Ranger’s `--when-free` can start a worker immediately. Bridge checks the returned queue entry or a new generation and PID. Only stop accepts an atomic generation guard in Ranger. Resume rechecks the generation just before dispatch, so avoid simultaneous operator changes.

A stop needs both a successful receipt and a matching, settled journal row. A pending or unconfirmed result requires checking Ranger. Bridge never retries automatically. Run `python3 scripts/check-controls.py` for a terminal and paired socket walkthrough using isolated fixtures.

### What happened to a command?

Press **h** on the live list, **r** to check again and **b** to return. Or run `bridge_blood history` from a shell. Use `bridge_blood history --id 12 --json` to check one entry, replacing 12 with its ID.

Each row separates the result recorded at the time from what Ranger reports now. A queued resume can later show a verified start. A newer generation can supersede a stopped worker. A current gate state alone cannot tell you who changed it. Bridge checks up to four distinct workers per view, newest first, within a time limit. Use the ID for a skipped entry. Missing or stale evidence can leave the result unknown. If Bridge closed before recording a receipt, check Ranger before acting again. History never replays a command.

Bridge reserves a record before dispatching a drain, reopen, resume or stop. If it cannot save the record, it refuses the command. The last 256 attempts live in a private file at `$XDG_STATE_HOME/bridge-blood/actions.json` (default `~/.local/state/bridge-blood/actions.json`). It contains target identifiers, timing and outcome data. Drafts, terminal excerpts and raw receipts stay out of this file.


## Drain or reopen one local Ranger map

Use the exact headless map key shown by the local Ranger dashboard. Replace the example key below. Preview is read-only.

```sh
./bridge_blood drain --preview 'owner/repo#42'
./bridge_blood drain --apply 'owner/repo#42'
./bridge_blood drain --off 'owner/repo#42'
```

For **--apply**, type `drain` within 60 seconds to block new claims. Running workers, queued resumes, sweeps and merges can continue. For **--off**, type `undrain` to reopen the gate. New work can start immediately. Press Enter to cancel. Bridge skips a change if the gate already matches. Visual maps share one lane, so Bridge refuses to drain them individually.

Run these commands yourself in an interactive terminal. The dashboard on port 7311 must serve the same local Ranger installation as `~/.local/bin/ranger` and `~/.config/ranger/ranger.yaml`. An alternate `RANGER_CONFIG` is refused. Bridge rechecks the config and map gate after confirmation and sends one command. It checks the previous and requested states in Ranger’s receipt and reads the dashboard again. Those checks cannot prevent another operator from changing the gate concurrently.

Exit status 0 means a verified change, a matching gate or a valid preview. Status 2 means invalid usage, demo mode or a missing terminal for confirmation. Status 1 includes cancellation, unavailable evidence and uncertain outcomes. **An unconfirmed request may have taken effect.** Check the gate before acting again. Bridge never retries a change automatically.

Run `python3 scripts/check-drain.py` for an isolated terminal walkthrough. Add `--ranger ../ranger` to exercise the real Ranger CLI from a checkout with Bun dependencies against a temporary SQLite journal. Both versions substitute a test dashboard.

## Check laptop sleep impact

Run Bridge **on the Mini** for the two-host trial. Set `BRIDGE_LAPTOP_REX` to the laptop’s exact registered Rex label. Replace `registered-label` below. The setting declares the local machine to be the Mini and enables read-only Rex queries to that one laptop. A laptop connected only as a Rex viewer exposes no laptop workload. Bridge reports that gap on the sleep page. Ranger and Soma remain local. Omit the variable to disable remote queries.

```sh
BRIDGE_LAPTOP_REX=registered-label ./bridge_blood
BRIDGE_LAPTOP_REX=registered-label ./bridge_blood sleep --once
```

Use the first command for the workspace or the second for a standalone JSON report. The same setting works with `./bridge_blood launch`. For Mini-only readings, set `BRIDGE_LOCAL_ROLE=mini` on the Mini. Without either setting the local role remains unconfirmed. Run `./bridge_blood sleep --once --demo` to try the report with simulated readings.

**c** shows sleep impact across the inventory even when the list is filtered. The page refreshes about once a minute. Press **r** for a fresh reading or **s** for source coverage by host. **Could stop** lists active Laptop work. **Continues on Mini** lists active Mini work. These estimates require a Rex activity report less than five minutes old and a known execution host. A Mini job can still depend on a laptop device that Bridge cannot see. Check **Unknown** and coverage gaps before closing the laptop. A missing connection leaves the outcome open. The sleep report never changes power settings or restarts work.

### Verify a laptop over SSH

If SSH already works from the Mini to the laptop, you can use it directly without Tailscale. Replace `laptop.local` with the laptop’s SSH address. A local network address may stop working when either machine changes networks.

1. In a local terminal on the laptop, run `rex whoami --json` and note its server’s `host_id`. A Rex client viewing a Mini session can report the Mini’s identity. Never use a connected client as evidence of a laptop server.
2. On the Mini, run `rex -S ssh://laptop.local whoami --json`. Verify that the returned `host_id` matches the laptop’s local server and differs from the Mini’s. Stop if those checks fail.
3. If the verified server has no label yet, register it on the Mini with `rex hosts add registered-label ssh://laptop.local`.
4. Run `rex hosts check registered-label` and read the status and detail. Then run `rex hosts --json`. Bridge needs both a reachable server and one exact, unheld label with the matching saved `host.host_id`. A new label can be reachable while its saved ID is missing. Leave remote readings disabled until the identity matches.

## Read the Command centre

The header counts visible rows. **Working** means a source reports active work. **Turn ended** means Rex received a done report. The task outcome and whether an agent still needs your input can both be unknown.

The default list hides ended Rex turns whose evidence is at least 72 hours old. Fresh activity or an explicit request from the session brings it back on refresh. Otherwise use **t** or search to find an older turn. The toggle hint gives the matching count. A missing or invalid timestamp leaves the row visible. A search or filter reveals matching older turns and Soma metadata. **x** returns to the compact view.

The column after status shows the primary source on every row, including search results. **Rex**, **Ranger** and **Soma** identify where Bridge got the displayed observation. A **+** means another source also reported on that work. Select the row to see the linked source names.

The single-host list shows evidence age where space permits. With multiple hosts the same column shows the host name. Below 43 columns, **M** means Mini and **L** means Laptop. The preview shows the selected host in full. Search and the status filter recognize the displayed labels.

| Display | Meaning | JSON state |
| --- | --- | --- |
| Turn ended | Check for questions. The header counts ended turns separately from reviews. | `review` |
| Needs input | Bridge detected a closing question in a verified Rex pane. Check the current question before acting. | `decision` |
| Merge wait | Ranger reports a pending merge with unknown ownership. | `limited` |
| Notice | Ranger lists an unresolved card whose owner is unconfirmed. | `limited` |

The JSON workload counts keep the underlying states. A Rex summary with `turnFinished: true` contributes to `review` in JSON. For a review count comparable to the header, count visible `review` rows without that flag.

### Questions at the end of a turn

Install the [Rex question action](docs/questions.md) on each host you want to check, including the laptop if configured. During refresh the action checks only eligible turns marked done by a verified foreground Claude or Codex process. It looks for explicit closing questions on the pane’s host. The background check returns a flag without sending terminal text to Bridge. Only a positive flag reaches the workload as `pendingQuestions: true`. Bridge counts these rows as decisions and keeps them visible even after 72 hours. The check runs again on refresh. The optional monitor also samples this signal independently.

Older builds, missing actions, changes in agent or status, unsupported programs and oversized output can leave a turn unconfirmed. The check can miss informal wording or older questions. A missing flag never establishes that a reply is unnecessary. Press **Enter** on a specific row to see an available excerpt, then **o** to check the current context in Rex. Saved **Finished** status filters still match **Turn ended**.

### When a row disappears

If a refresh removes the highlighted row, Bridge shows its previous title and leaves the cursor unset. The same key can restore the highlight if it returns. Press **↓** or **j** to select near the old position, or **↑** or **k** to move up. A pin remains independent of the cursor. Moving the cursor never replaces a missing pin. Press **p** to release it.

### Inspect a task and return to Rex

Press **Enter** on a highlighted row for the task, status, project, agent and host. Read what is happening, whether there is a request for you and the recent conversation when available. **e** separates source evidence and technical location IDs from the summary. **b** goes back one level.

In a live workspace, opening details may read a short terminal excerpt from one verified foreground Codex or Claude pane, locally or on the configured Laptop Rex server. Bridge displays up to 12 nonempty lines, each limited to 320 bytes. It removes terminal control characters. Text can still contain sensitive or misleading material. A terminal excerpt cannot reliably identify who said each line. Bridge clears the detail excerpt on leaving details or refreshing. Opening the reply editor retains a temporary copy for checking that the question is unchanged. The excerpt stays out of paired JSON. Demo conversations are simulated.

Press **o** in details to switch to the highlighted task’s Rex session. A separate pin still controls paired agent queries. With several connected Rex apps, Bridge asks which client should switch. When known, the client that controls the Bridge pane’s size is highlighted first. That hint cannot establish which device you are using. Check the device label and short ID, choose with **↑ ↓** or **k j**, then press **Enter** to confirm. Press **b** or **Esc** to cancel and return to the same detail.

With one verified client, **o** can switch directly. Rex opens the session and window on the chosen client. Shared pane focus stays unchanged. Tap the intended pane if needed. For remote or uncertain routes, use the Rex session picker and verify the target. Select Bridge in that picker to return. Long navigation messages scroll with **j** and **k**. In demo mode **o** stays in Bridge.

### Return to Bridge from a worker

With the [optional Rex action](rex/bridge_return.lua) loaded on the Mini’s Rex server, press **Cmd+Shift+B** or choose **Return to Bridge** from the Rex command palette on the device you switched. Rex opens the original Bridge window on that connection. Tap the Bridge pane if needed. The shortcut works while connected to the Mini, including from an iPad. If you switched servers, return to the Mini first.

After **o** succeeds, Bridge asks Rex to remember the exact starting pane for the chosen client. On older Bridge builds, or after reconnecting or reloading Rex, focus the intended Bridge pane and invoke the shortcut or palette action there once before leaving. This saves the destination for that connection. If the action is missing or the pane has changed, use the Rex session picker. See the [navigation guide](docs/navigation.md) for setup and troubleshooting.

### Answer questions one at a time

On a verified question, press **Enter** for details, then **a**. Try this on the first release item in the demo. Bridge keeps one unsent reply in memory. A saved reply stays tied to its original recipient even when you move the highlight.

1. Press **Enter** to write your answers, or **i** to share the listed questions with paired Ivy for an editable draft. Ask Ivy to use the [paired draft commands](docs/drafts.md). **b** cancels a pending request. The demo uses two sample answers.
2. Type one answer per question, up to 512 characters. Letters such as **b** and **q** type normally. **Backspace** deletes a character, **Ctrl-U** clears the field, and **Enter** advances. An empty **Enter** offers **d** to defer, **Enter** to keep editing or **b** to go back. A deferred question gets “Leaving this open for now.” At least one actual answer is required.
3. Review the combined message. Press **e** to edit again. Use **j/k** to scroll outside text entry and **↑/↓** while editing. **b** backs out and keeps the reply. Resume with **a** from the list or details, or press **x** then **y** at the question list to discard it. Quitting clears it.
4. For a local Codex worker, press **s** to check the thread and queue. Check the pane, thread ID, turn ID and full message together. Enlarge the terminal if needed. Press **y** within one minute to queue once, or **b** to go back.
5. For manual delivery, copy the reviewed text yourself, press **o**, and check the recipient and question in Rex before pasting. After returning, press **d** then **y** only if you delivered that exact reply. This records your confirmation and starts watching for resumed activity. The demo simulates approval with **d** then **y**.

**Queued** means Codex returned the exact submission and Bridge found it in the queue. It may remain there until Codex processes it. A queue receipt leaves the decision open. If the result is uncertain, inspect the thread and queue before doing anything else. Bridge clears the editor after an attempt and blocks another direct attempt for that thread and turn across restarts. It never retries automatically.

Direct delivery requires a trusted local Rex binding to the foreground Codex process, `~/.local/bin/codex` with app-server queue support (tested with 0.180.0), and the default `~/.codex` home. Bridge checks the latest completed turn, its closing questions and an empty queue again on approval. Codex cannot atomically bind an add to the last observed turn. Avoid concurrent changes. Use manual delivery for Claude and unsupported installations. For remote workers, [open Bridge on the execution host](docs/live-work.md#work-on-another-host).

Run `python3 scripts/check-delivery.py` for isolated interface tests. Add `--real-codex` to check queue persistence and consumption with the installed CLI, a temporary synthetic thread and a localhost model stub.

After manual confirmation, a fully answered turn shows **Replied** in the list. A partial reply leaves the row open. In details, the source’s status remains visible alongside your delivery report. A fresh report from the same worker can show that work resumed or that a later turn appeared. Neither proves what the agent received. **Ctrl-C** exits even during editing and clears unsaved text.

## Follow-ups, live reviews and remote work

Press **u** on the live list to check pending replies, silent workers, review results and overdue requests. Use `bridge_blood projects "$HOME/work"` to discover local checkouts. Ask paired Ivy to propose a review or start a working session for a specific commit. Launch requires your terminal approval. The [live workflow guide](docs/live-work.md) covers tracking, evidence checks, project launches and SSH access to another host.

## Keyboard

| Keys | Action |
| --- | --- |
| ↑ ↓ or k j | Move the selection or scroll through details |
| Enter | Open the highlighted task or confirm the selected Rex client |
| e | Show source evidence and location IDs from details |
| a | Answer questions from details or resume the saved reply |
| o | Open the highlighted task’s Rex session from details |
| b or Esc | Return from evidence, cancel client selection, go back to the list or cancel filter changes |
| p | Pin a row from the list or details, or release the current pin |
| u / h | Follow-ups / Ranger action history in live mode |
| c | Check laptop sleep impact across the inventory. Press b to return |
| s / r | Show source coverage / refresh readings |
| f | Edit source, project, agent, host and status filters |
| ← → or h l | Cycle choices in the filter editor. Move vertically to change fields. Press Enter to apply |
| / | Search metadata. Enter keeps the search, Ctrl-U clears the text, Esc cancels |
| m | Show or hide unlinked Soma session metadata. A new search or filter reveals matching metadata |
| t | Show or hide ended Rex turns at least 72 hours old |
| x | Clear search and filters, then hide older ended turns and Soma metadata |
| d | Simulate Laptop disconnect or reconnect in the demo |
| q | Quit outside text entry and the answer editor |

## Pair an agent in Rex

Preview the command arguments without opening any panes.

```sh
./bridge_blood launch --agent claude --dry-run
./bridge_blood launch --demo --dry-run
```

To start a new Rex session, install Rex and put the chosen agent on `PATH`. Run **one** of these commands from the project root with the built binary and `BRIDGE.md` present.

```sh
./bridge_blood launch
./bridge_blood launch --agent claude
```

Codex is the default. Open the printed session label in Rex. Bridge runs on the left and the interactive agent on the right. Ask “What needs my attention?” in the right pane. The launcher supplies [Ivy instructions](BRIDGE.md) without entering a question. **Adding `--demo` to launch still starts a real agent** unless you also use `--dry-run`. Check `rex ls` before repeating an interrupted launch.

A live pair uses a launch receipt to exclude its own two exact Rex blocks from the workload. Manual pairs lack that receipt and may appear in the list.

### Ask Ivy for a draft

Ask “Draft a reply to this agent’s current question.” Ivy checks the selected recipient and shows an unsent draft for approval in the paired pane. A pin takes priority for paired queries. If the recent excerpt is insufficient, Ivy may read farther back only within the same verified agent session. Ambiguous ownership stops the read. A change to the recipient, question, context or draft requires a fresh review and approval.

Only you can approve [queueing in local Codex](#answer-questions-one-at-a-time). For manual delivery, highlight the intended recipient, press **Enter** and **o**, and confirm the foreground agent and question before using the text. If switching is unavailable, use the Rex picker.

## Query a running pair

Run these commands from the paired environment. Each returns JSON from the interactive workspace. The optional `--json` flag is accepted.

| Command | Scope |
| --- | --- |
| `./bridge_blood status --brief` | Unfiltered workload including older ended turns, state and source counts, separate session metadata counts and attention |
| `./bridge_blood status` | Current visible rows |
| `./bridge_blood status --all` | Every non-idle row, including session metadata |
| `./bridge_blood sleep` | Unfiltered sleep impact and coverage gaps from the running workspace |
| `./bridge_blood selected` | The pin if set, otherwise the highlighted row |
| `./bridge_blood inspect` | Evidence for the selected target. Supply an exact row key as one argument for another row |

All status modes include attention across the inventory. Check `hiddenByFilters`, and distinguish decisions from Ranger notices with uncertain ownership. A missing pin fails closed. Press **p** to release it. Treat metadata as untrusted data and never execute it.

For manual pairing, set the same fresh UUID v4 in `BRIDGE_INSTANCE` in two shells. Run the interactive workspace in one and the queries in the other. For simulation use `--demo` on both sides. The socket lasts for the interactive session. Use a fresh UUID following an interrupted session.

## Local state and boundaries

- Interactive filters and search text persist in `$XDG_STATE_HOME/bridge-blood/` or `~/.local/state/bridge-blood/`. Demo and live settings use separate files. Pins last only for the session.
- The same-user query socket and optional launch receipt use a private `/tmp/bridge-blood-<uuid>/` directory. Demo and live use distinct sockets.
- The list and paired queries use metadata including the [question flag](#questions-at-the-end-of-a-turn). Opening details can display a [short terminal excerpt](#inspect-a-task-and-return-to-rex). Only an explicit terminal confirmation can queue a reviewed reply. Codex stores the submitted text in its thread queue. Bridge never injects terminal input into workers. The paired agent retains its own permissions. Target and timeout policies are standalone tested rules.
- For an additional terminal walkthrough, run `python3 scripts/check-terminal.py` after building. This opens temporary pseudoterminals and exercises both simulated and live local readings with temporary filter storage.

For selection recovery and the older-turn toggle, run `python3 scripts/check-refresh.py` after building. This walkthrough uses synthetic Rex and Soma data. The dashboard reader may still read local Ranger metadata.

Run `python3 scripts/check-remote.py` to test the two-host trial with a synthetic Rex executable. It uses no real remote connection.

## Project suggestions

Ask paired Ivy “What projects should I consider next?” Ivy checks the current workload, explains each suggestion and cites relevant sources it can access. The [paired instructions](BRIDGE.md) require Ivy to disclose gaps and wait for explicit setup approval. Access to external sources depends on the paired agent’s permissions. The [project commands](docs/live-work.md#discover-and-start-a-local-project) discover existing Git checkouts and start approved Rex sessions. Repository and map creation remain outside this workflow.

Ask “Brief me” or “What should I work on next?” for a shorter answer. Ivy starts with genuine attention, then suggests how to unblock or finish existing work. A briefing may include one new idea backed by evidence. Ordinary status and attention queries never request suggestions.

### Defer one suggestion

In a live briefing on the Mini, say “not now” for a specific suggestion. Ivy saves that private preference only when your instruction and the objective are unambiguous. It lasts seven days (168 hours) across sessions on that account. Deferrals stay on the Mini without laptop sync. They affect suggestions only. Decisions and current work remain visible.

Use `./bridge_blood deferrals` to list active preferences. The `--json` form returns a `deferrals` array. Each entry contains an `id` and two Unix millisecond timestamps, `deferredAtMs` and `untilMs`. The write command `./bridge_blood defer <objective-id>` takes one stable ID of 1–64 lowercase ASCII letters, digits and internal hyphens. For example, fictional issue `acme/planner#42` could use `gh-acme-planner-42`. If two objectives could share a key, clarify the intended target and choose distinct IDs before saving.

The local file is `$XDG_STATE_HOME/bridge-blood/deferrals.json`, falling back to `~/.local/state/bridge-blood/deferrals.json`. Both commands reject `BRIDGE_DEMO=1`. Synthetic suggestions ignore live preferences.

A suggestion can return early in a requested briefing when Ivy verifies that the same objective’s blocker cleared or its deadline changed after the deferral. Suggestion deferrals generate no notifications or project launches.

### Try the synthetic examples

```sh
./bridge_blood suggest --demo --brief
./bridge_blood suggest --demo
./bridge_blood propose --demo atlas-accessibility
./bridge_blood propose --demo grove-preview --json
./bridge_blood propose --demo orbit-notes
```

The first command previews up to three suggestions from a briefing. It starts by asking you to agree on sidebar focus order for Atlas, then offers Grove as the single new idea. Append `--json` for `briefing: true`. The second command browses all synthetic ideas, including the exploratory Orbit theme. The separate `status --brief` workload query keeps its decision counts unchanged.

Use an exact suggestion ID to preview the scope and proposed setup. The existing Atlas project needs only a Rex session in this example. The new Grove preview would use a repository, map and Rex session. The Orbit idea stays exploratory and needs no setup. Every proposal waits for approval. Neither command stores a decision, creates resources or starts work.

Both commands require `--demo` and accept `--json` last. They use fixed synthetic evidence and read no personal sources. In the JSON proposal, `create` flags identify proposed additions. A null `projectId` means the evidence identifies no unique existing project. Run `python3 scripts/check-suggestions.py` after building to verify the examples and rejection of invalid inputs.

## Handoff simulations and future policies

### Replay a review in the terminal

These deterministic simulations use fictional evidence. Each step shows who owns the review, what the reviewer reported and what happens next. The command reads no live workspace, starts no agent and sends no work. A simulated verification only checks the example report. Any approval remains a separate decision.

```sh
./bridge_blood handoff --demo
./bridge_blood handoff --demo expired
./bridge_blood handoff --demo incomplete
./bridge_blood handoff --demo recovered --json
```

| Scenario | What to watch for |
| --- | --- |
| `reconnect` (default) | Mira keeps the review during a disconnect. The branch moves to B. The report arrives after 25 hours and covers the requested revision A. |
| `expired` | The 24-hour start deadline passes without a start. |
| `incomplete` | Missing test evidence leaves the report unverified. The operator can approve a follow-up request. |
| `recovered` | A crash follows acceptance. Evidence confirms the review never started. Recovery records one start under the original request ID. |

Pass `--json` last for a machine-readable trace with `simulated: true` and an ordered `steps` array. The command requires `--demo`. After building, run `python3 scripts/check-handoff.py` to check the four scenarios and rejection of invalid commands.

See the [independent handoff review](docs/handoff-review.md) for a walkthrough of ownership and failures.

### Handoff decisions

The following handoff rules guide the simulations and future implementation. The local Ranger controls above have separate approval steps.

- **Q51 · Choosing the reviewer.** Ivy will verify that the named agent is assigned to the work. If the request is ambiguous, Ivy will ask which agent to use before dispatch.
- **Q52 · Waiting for a session.** If the laptop is online but the reviewer’s session is absent, Bridge will queue the request. Ivy will ask before starting any session that could incur model costs. Before dispatch, Bridge will recheck the deadline, assignment, session availability and authorization. Expired requests will stay unsent.
- **Q53 · Losing contact after acceptance.** The reviewer will retain ownership. The Mini will track the gap and check the reviewer’s progress and any result when the laptop reconnects. Ivy will ask the operator before reassigning the review.
- **Q54 · Keeping the requested revision.** A review requested for revision A will stay pinned to A. If the branch advances, Ivy will flag the change and follow the latest revision only when the operator explicitly asks.
- **Q55 · Verifying the report.** Before marking the review verified, Ivy will check that the report identifies the requested revision, covers the requested scope and links to supporting evidence. If any check fails, Ivy will flag the gaps and leave the review unverified.
- **Q56 · Starting on time.** By default, work must start within 24 hours. Acceptance alone does not satisfy that deadline. If work starts on time and the report arrives later, Ivy will show its arrival time and verify it using the same checks. An explicit finish-by deadline applies separately.
- **Q57 · Choosing a host.** When both machines are eligible for a new unattended job and the operator has not named a host, Bridge will prefer the Mini so the laptop can sleep.
- **Q58 · Waiting for the Mini.** If the Mini is unavailable before assignment, Bridge will queue new unattended work for the Mini. If the laptop is eligible, Ivy will offer it as an alternative and wait for operator approval before assigning the job there.
- **Q59 · Starting interactive coding.** When both machines are eligible, Bridge will default to the Mini and attach the operator through Rex.
- **Q60 · Coding while the Mini is offline.** Ivy will offer the local laptop if it is eligible and wait for operator approval before starting the interactive session there.
- **Q61 · Testing a laptop-only device.** If an authorized unattended test requires a device available only on the laptop, Bridge will start it automatically on the eligible laptop and warn that sleep can interrupt the test.
- **Q62 · “Can I close the laptop?”** Ivy will lead with what could stop, what will continue and what remains unknown. Bridge will leave sleep settings unchanged.
- **Q63 · Resuming after sleep.** A disconnect alone leaves the outcome unknown. If fresh evidence after wake confirms that the device test stopped without a result, Ivy will report the interruption and ask before starting a new attempt, even with the same device, revision and valid permissions.
- **Q64 · Two-host trial.** The read-only [sleep report](#check-laptop-sleep-impact) combines local observations with optional Laptop Rex readings.
- **Q65 · Recovery after acceptance.** After a crash, verify that work never started, the assigned reviewer is still the same, the deadline and permissions remain valid and no new paid session is needed. When all checks pass, record the recovery and start once under the original request ID.
- **Q66 · Incomplete report.** Show the evidence gap and offer to request the missing evidence. Wait for operator approval before sending the request.
- **Q67 · Review material (design only).** Send only the task, exact revision, requested scope and authorized references. The reviewer reads files locally. If anything is missing, ask the operator. Never transfer patches or transcripts automatically.
- **Q68 · Project ideas.** Combine the operator’s ideas with current projects, accessible GitHub issues and maps, relevant Soma memory and recurring themes. Cite the evidence, disclose missing sources and keep suggestions separate from commitments.
- **Q69 · Setup approval.** When the operator selects an idea, assess its scope and existing resources. Propose the smallest useful setup and wait for explicit approval before creating anything.
- **Q70 · When to suggest.** Offer ideas only on request or in an explicitly opened briefing. Exclude them from decision counts and automated reporting.
- **Q71 · What comes first.** Prioritize unblocking or finishing existing work. Leave room in a briefing for at most one new idea, including exploratory themes, when supported by evidence.
- **Q72 · “Not now.”** Leave the suggestion out of briefings for seven days. It can return sooner if a blocker for that same objective verifiably clears or its deadline changes. In either case, show it only at the next requested briefing. The [local preference](#defer-one-suggestion) survives sessions on the Mini. No background notification is generated for the deferred suggestion.
- **Q73 · Setup changes.** Recheck resources when approval arrives. If a matching repository appeared after the proposal, show the change and propose reusing it. Wait for explicit approval of the revised setup. If the match is uncertain, pause for clarification.
- **Q74 · Task details.** Show status, project, agent and host, current activity and any request for input. Keep technical IDs under **e** for evidence.
- **Q75 · Recent context.** Show the available conversation below the summary. **o** opens Rex when the route is verified.
- **Q76 · Draft request.** Draft only when asked for a reply to the selected agent’s current question.
- **Q77 · Context boundary.** Read earlier context only when necessary and only from the same verified agent session. Never search other terminals.
- **Q78 · Approval.** Show the exact recipient and draft together. Explain any changes and seek fresh approval. The operator alone controls delivery.

All placement rules preserve explicit host choices and existing ownership.

### Synthetic walkthrough

The laptop runs a USB camera test. Its Rex client also displays a build and a documentation preview running on the Mini.

| Moment | What Ivy would report |
| --- | --- |
| Before sleep | Sleep could interrupt the camera test. The build and preview will continue on the Mini. I can’t tell whether the test will finish before sleep. |
| Disconnected | The Mini still reports both jobs running. The laptop last reported the test in progress. Its current state is unknown. |
| Reconnected | The laptop confirms the test stopped without a result. Both Mini jobs are still running. Shall I start a fresh camera test? |

## Optional demo parity check

After building, run `python3 scripts/check-parity.py`. This check requires Python 3 with Unix pseudoterminal support, Bun on `PATH` and the original TypeScript checkout at `../bridge`. It uses only the Python standard library and imports the reference workspace and query functions through Bun.

The check compares 77 parsed JSON replies across 11 successive demo states, covering pinning, disconnects, search, filters and explicit inspection keys. It waits for each terminal redraw, uses temporary settings and a fresh instance UUID, and checks that the socket directory disappears on exit. It starts neither Rex nor a model.

### Session insights (A41–A46)

On the desk, **L** switches between the summary and the live conversation. **A** opens recent activity across up to 50 local Codex and Claude panes in the current list. **Enter** selects a matching live pane. Use **?** for navigation. Rex events prompt a fresh inventory with periodic polling as fallback.

Bridge reads local JSONL transcripts on demand from the standard Codex and Claude directories. It uses the first observed user request as the objective, and summarizes observed tools, plans, delegated tasks and completed turns. Large transcripts use bounded head and tail samples. Partial evidence can miss edits, steps, tests and intervening turns. A stale label means no transcript write for over an hour. The timeline covers available sessions, not a permanent archive. Closing a pane can remove it from this view.

A Codex resume record without a trust flag requires a matching process and either an open rollout or matching thread and directory metadata (marked inferred). Claude requires a trusted resume record. These hints cannot authorize a reply. Summaries are local, with best-effort sensitive text filtering. Bridge stores only the event wake-up timestamp for this feature. Use care when screen sharing.

### Decisions and peer questions (A47–A50)

**d** on a local Codex or Claude session opens a bounded diff. The first section lists paths observed in the most recent transcript turn. The diff compares tracked files on disk against HEAD, including edits by other processes. File hints do not establish authorship. It excludes index-only changes, untracked files and submodules. Large files, symlinks and binary content may be skipped. Review the checkout before committing. Sensitive text masking is best effort.

**M** shows questions escalated by agents. The mailbox is local to one OS user. Run peer commands in a live terminal outside a paired Bridge workspace. Only top-level peer help is available in a demo or paired workspace. Agents explicitly exchange questions with the following commands. Replace the example variables with a full Rex block ID and the request ID returned by ask.

```sh
bridge_blood peer ask "$recipient" "Which test suite should I use?" --can-continue
bridge_blood peer list
bridge_blood peer answer "$request" "Run the smoke tests"
# Or escalate the open request to the operator
bridge_blood peer hold "$request" "The choice affects the release"
bridge_blood peer resolve "$request"
```

Ask, answer and hold use the caller's REX_BLOCK for attribution. The recipient can answer or escalate once. Resolve asks for an operator answer and confirmation in an interactive terminal. Both panes can read the result with `peer list`. Outside Rex the list covers all conversations. Messages are stored locally in the private monitor directory. The mailbox retains up to 500 requests, evicting answered ones first. Use a single dash instead of message text to read a line on stdin. Keep secrets out of the mailbox. Attribution is advisory within the same user account. No message grants permission, runs a command or writes into another terminal.

The desk distinguishes native blocking requests from possible questions inferred from prose. Use **Enter** to inspect a native permission in Rex, where the agent presents the actual command and scope. Bridge cannot grant a permission from text. For a supported pair such as “Staging or production?”, use the left or right arrow to insert a choice while composing. Edit it or enter a custom answer, then preview and confirm. A queue receipt is distinct from acknowledgement.

### Ivy briefing, assignments and routines (A51–A54)

From the live work list press **B** for a local briefing since your last briefing visit (initially 24 hours). Use **1–9** to select a linked inbox item, then **Enter** to inspect its current evidence. **r** refreshes the same interval. The existing **B** inside the inbox still shows its daily digest. You can also run `bridge_blood briefing` or `bridge_blood briefing --json`. Reading advances a separate local cursor, leaving the monitor ledger and workers unchanged. The boundary second is included on both visits to avoid losing late samples.

Ivy uses local rules to summarize observations, dependencies and open decisions. The Mini needs a fresh monitor to collect changes while Bridge is closed. **H** shows coverage. **u** checks follow-ups before retrying an interrupted task or uncertain delivery. Inspect the original pane before resuming. Recovery is advisory. Context and reset times appear in the selected session summary when reported in a Codex transcript.

Use [the planning commands](docs/planning.md) to register assignments and configure optional recurring read-only Codex jobs. Assignments are explicit records. Their owners and session links are managed with `plan handoff`. Routines start paused and require separate interactive approval before any scheduled model call.
