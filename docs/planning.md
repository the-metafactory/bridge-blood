# Assignments and routines

Use `bridge_blood plan list` for the local inventory. Commands print JSON. Use the returned IDs with `bridge_blood plan show ID` for history. Ivy's briefing summarizes dependencies, owners, outcomes and upcoming runs.

## Track an assignment

Create the prerequisite first. Substitute the IDs printed by each command.

```sh
bridge_blood plan add shop alex "Verify checkout totals" --session "review-1"
bridge_blood plan add mobile sam "Update the order summary" --depends FIRST_ID
bridge_blood plan handoff FIRST_ID ivy --session "review-2"
bridge_blood plan show FIRST_ID
bridge_blood plan finish FIRST_ID "Six tests passed"
bridge_blood plan show SECOND_ID
```

Assignments are local records. They survive terminal closure. Handoff changes the owner and replaces the optional session reference while retaining the history. It sends no commands to Rex. An assignment with open dependencies is blocked until all of them finish. The prerequisite shows which assignments it blocks. Session references are for finding the work, never for delivering replies.

## Schedule a read-only review

On a Mini with monitoring enabled, create a routine using a physical Git checkout root, an interval in minutes and a one-line prompt. Use only trusted projects. The checkout needs an existing commit.

```sh
bridge_blood plan routine /absolute/path/to/shop 1440 "Report flaky tests from recent commits"
bridge_blood plan show ROUTINE_ID
bridge_blood plan resume ROUTINE_ID
bridge_blood plan pause ROUTINE_ID
```

Routines start paused. Resume shows the project, prompt and frequency. Type the routine ID in the terminal to authorize unattended runs. The first run is due one interval later. The monitor checks for due work on each tick and skips missed intervals. Pause stops future launches. An already running review can finish. Times in JSON are Unix seconds. The briefing uses Zurich time.

Each review uses the local signed-in Codex CLI in ephemeral read-only mode. It can send context to the model and use credits. The runner passes the prompt over stdin. It records up to 500 characters of the result with best-effort masking. Keep secrets out of project labels, assignments and prompts. The monitor stores these records in its private state directory. Creation arguments may be visible in shell history and process listings.

A timeout after two minutes, failed launch or lost runner pauses the routine. Inspect the checkout and `plan show ROUTINE_ID` before resuming. A missing or replaced checkout requires a new routine. The latest 20 runs are retained per routine. The local inventory holds up to 32 routines and 500 assignments with up to 32 prerequisites each. Intervals range from 5 to 525600 minutes.

## Retire a record

Use `bridge_blood plan remove ID` in a terminal and enter the ID again after inspecting the record. Removal permanently discards the local history. A routine must be paused and have no active run. An assignment must be finished and have no references in other assignments, including completed ones. Remove finished dependent assignments first.

## Verify the installed CLI

Run `/usr/bin/python3 -B scripts/check-planning.py --codex-flags` from the repository to check whether the installed Codex CLI parses the scheduler's arguments. This invokes help offline and checks that an unsupported flag fails. The regular test uses a substitute executable for scheduling. Neither test sends a prompt to a model or verifies live provider behavior.
