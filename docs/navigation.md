# Opening a Rex window and returning to Bridge

1. Highlight a row, press **Enter** and confirm the task. **o** follows this highlight even if another row is pinned for Ivy.
2. Note the Bridge session name in Rex’s session picker. Press **o** in the detail view.
3. If **Choose Rex client** appears, check the device label, platform and short ID. For example, to switch on your iPad, highlight its iOS entry with **↑/↓** or **j/k** and press **Enter**. **b** or **Esc** cancels. If you cannot identify the device, cancel and use the session picker on that device.
4. Rex opens the requested session and window when the client accepts the action. **Tap the intended pane** if another pane has focus. Check what the device actually displayed before interacting with it.
5. To return, open the Rex session picker again, choose the original host and Bridge session, and tap the Bridge pane. **b** returns from detail to the list once Bridge is visible. Bridge never sends a return key to a worker.

## If the switch fails

- **Rex for iOS refused the switch.** On your iPad, open Rex **Settings → General → Remote Control**. Enable it only if you want the app to accept remote actions. You can always navigate manually. Bridge leaves this setting unchanged.
- **Rex picker.** Use the displayed host, session and window in Rex’s own session picker. If names are shortened or ambiguous, check **e** for full identifiers. A laptop server requires its own iPad connection even if the Mini can read its metadata.
- **Pane or client changed.** Press **r** to refresh, inspect the task again and press **o**. Reconnecting can change device IDs. If a request timed out, check the device before retrying.

## What Bridge checks

Rex uses the block owner to determine terminal size. The installed Rex API describes this in `rex api describe com.superlogical.terminal.size`. Ownership alone cannot identify who pressed a key. With several apps attached, Bridge highlights the size owner when known and waits for explicit device confirmation. A single attached app can switch directly if it owns the Bridge block and agrees with any explicit client selection.

Bridge verifies its foreground process, the local server, the active source window and the attached apps. It requires a single live target with matching host, session, window, block, foreground PID and process name. On confirmation Bridge rechecks both sides and addresses the selected full client ID even if the list order has changed. A changed app list, device label or target cancels the switch.

Bridge uses the Rex client action `session.select` with explicit session and window IDs. It never changes shared block focus, sends worker input or retries automatically. A successful command can return no output. Bridge reports the request without claiming to have observed the device screen.

The simulation never switches sessions. Run `python3 scripts/check-navigation.py` after building for a 46-column walkthrough with a fake Rex executable. The workspace may still read local Ranger dashboard metadata. The test sends no commands to a real Rex app.
