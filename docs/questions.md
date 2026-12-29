# Detecting questions on a Rex host

Bridge checks for closing questions during inventory refresh. A positive result marks the row **Needs input**, even if the agent reported a finished turn more than 72 hours ago. Use **Enter** for the available excerpt and **o** to verify the question before acting. Bridge never replies automatically.

## Enable on a laptop or Mini

Run these steps **on each Rex server** you want to check. The laptop needs its own installation even if the Mini can already connect to it. These instructions assume the default macOS or Linux Rex configuration directory. If the server uses a custom config, use the directory containing its active `init.lua`.

1. From the Bridge checkout, copy [bridge_questions.lua](../rex/bridge_questions.lua) and [bridge_detect.lua](../rex/bridge_detect.lua) beside that server’s `init.lua`. Back up any existing files before replacing them. For a first installation with the default configuration, use the following commands.

   ```sh
   dir="${XDG_CONFIG_HOME:-$HOME/.config}/rex"
   mkdir -p "$dir"
   cp -i rex/bridge_questions.lua rex/bridge_detect.lua "$dir/"
   ```

2. Keep your existing bindings. Add the following line once to `init.lua`, creating it if needed.

   ```lua
   require("bridge_detect")
   ```

3. Run `rex config check` on that host. Confirm the report includes `bridge_detect` and resolves both modules without errors. Then run `rex config reload`. Reloading clears temporary [Bridge return routes](navigation.md). In the intended Bridge pane, press **⌘⇧B** or choose **Return to Bridge** to remember that window again.
4. Refresh Bridge with **r**. To disable detection, remove the require line on the relevant server and check and reload again.

## What counts as a question

Bridge recognizes structured closing questions and direct standalone requests such as “Should I publish the guide?” An earlier teammate report ending in an ellipsis does not prevent a fresh closing question from being recognized. Claude’s “new task? /clear to save 119.2k tokens” hint above the prompt is interface text. The detector skips that hint and checks the agent’s preceding words. The hint alone leaves the turn under **Turn ended**.

Claude can restore file and skill references while a session is idle. When the complete idle-compaction notice appears immediately above the prompt, Bridge skips that notice and the adjacent restoration lines. An earlier closing question can still need input. A suggested response such as “yes, update them” at the prompt does not establish that the operator answered. Restoration lines and a suggestion alone never create a decision.

If `bridge_detect` is already installed and only the question rules changed, back up and replace just `bridge_questions.lua` on each affected server. Check and reload the configuration as in step 3, then refresh Bridge. The laptop and Mini load their rules independently.

## Evidence and limits

The action checks the exact host, session, window, block, foreground Claude or Codex process, and timestamp of its completed report. It checks them again before returning a positive result. Rex formats the terminal on its own server. The classifier examines a UTF-8 suffix of at most 4,096 bytes. The action returns two Boolean flags. `pending` means a question was detected. `checked` distinguishes a verified negative from an unavailable check. An older detector can still signal a positive result. No background terminal text is forwarded to Bridge, stored in the inventory, or included in paired replies.

A question is a hint. Older text, examples and unusual formatting can mislead the detector. A missing action, stale owner, changed turn, oversized terminal or unsupported prompt leaves the original turn status in place. Each refresh recomputes the flag. Opening details is a separate, explicit read of a short terminal excerpt.

Run `python3 scripts/check-questions.py` to exercise the classifier. Run `python3 scripts/check-question-refresh.py` to test numbered questions, standalone requests and idle-compaction notices with and without an earlier question. It checks local and simulated remote inventories, ownership mismatches, the missing-action fallback and exclusion of terminal text from replies. These tests use disposable Rex servers and synthetic input.
