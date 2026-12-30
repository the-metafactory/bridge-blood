# Follow work across restarts

From the live task list press **u** for follow-ups, **r** to refresh, **j/k** to scroll and **b** to return. Press **h** for Ranger command history. The list includes unanswered questions, decisions, review requests and workers without a reported update for at least 30 minutes. Silence is a reason to inspect the worker. It cannot establish that the worker stopped.

```sh
bridge_blood followups
bridge_blood followups --json
bridge_blood followups --id "$REQUEST_ID" --json
```

The overview checks the three newest outstanding replies. Use the request ID to check an older receipt without scanning the live workload. Compare the recorded status with the evidence from this check. An empty queue can mean removal, cancellation or consumption. Bridge requires the same client message ID in a subsequent Codex user message to report consumption. It looks through the eight most recent turns. A missing identifier, incomplete listing or offline agent can leave the result unknown. A completed turn alone cannot prove that the reply was understood.

Bridge reserves one private record per thread and turn before queueing. A crash leaves the reservation in place and prevents automatic replay. If a result is uncertain, inspect the target before any manual delivery. Records live under `$XDG_STATE_HOME/bridge-blood/followups` or `~/.local/state/bridge-blood/followups`. They retain request IDs, timing, ownership, project paths and commit identifiers. Reply text stays out of this directory. Reviewer reports and operator-verified copies can contain sensitive material. Protect the whole directory, including backups. Records remain on the host where the action ran.

## Discover and start a local project

```sh
bridge_blood projects "$HOME/work" --json
bridge_blood projects --start "$REPO" "$SHA"
```

Choose an explicit parent directory. Bridge lists eligible Git checkouts one level below it, newest commit first, and skips hidden folders and symlinks. The evidence is the latest commit subject, time and full hash. Recent activity alone does not establish priority. Copy the physical path and full revision from the listing into the second command. Review the target and type **start** within a minute to create an interactive Codex session in Rex. The checkout can include uncommitted files. Bridge rechecks HEAD before launch and leaves the checkout intact.

## Ask for a review

Ask paired Ivy to review the latest commit of a specific checkout or to start an interactive session there. Return to the task list first. Check the whole proposal, then press **y** once within a minute or **b** to cancel. A request ID in an Ivy proposal identifies the proposed job. Tracking begins when you approve it. Each approved launch can incur model charges. For direct terminal use run the following commands.

```sh
bridge_blood handoff --review "$REPO" "$SHA"
bridge_blood followups --id "$REQUEST_ID"
bridge_blood handoff --report "$REQUEST_ID"
bridge_blood handoff --verify "$REQUEST_ID"
```

The first command asks you to type **review**. Bridge starts a dedicated local Rex session running `~/.local/bin/codex exec` with the read-only sandbox. It asks Codex to inspect the pinned commit for correctness and test coverage. The owner is the Rex session ID. Session creation establishes the launch receipt. Check Rex if no report arrives. Bridge never automatically reassigns or repeats the job. The list checks for ready and overdue reports on refresh. A review without a usable report after 24 hours is overdue. The optional [monitor](monitor.md) can include these items in a briefing.

The report must name the requested commit and include findings on correctness and tests, evidence and a verdict. The report view flags a changed or unavailable HEAD. Check the evidence yourself before typing **verify** to record your assessment and save the exact reviewed copy. Verification grants no merge, publication or deployment permission.

## Work on another host

Install the same Bridge build and the `~/.local/bin/bridge_blood` launcher on the destination. The launcher must enter the package directory and forward all arguments. Configure Rex, Ranger, Codex and question detection there as for local use. Set up a trusted SSH alias and known host key first. Obtain the target Rex host UUID independently with `rex whoami --json` on that host.

```sh
bridge_blood remote laptop "$REX_HOST_UUID"
```

This opens the target's interactive Bridge over SSH with a **REMOTE** banner. It requires noninteractive SSH authentication and strict host-key verification. A mismatched Rex identity prevents startup. Bridge checks the identity again before control confirmation or reply submission. Use **D**, **R**, **X** and the reply editor on the remote host. The original dashboard's remote rows remain observational. Direct queueing still requires a verified Codex thread on the execution host. A disconnect after approval leaves the outcome uncertain. Reconnect and check **h** or **u** before retrying.
