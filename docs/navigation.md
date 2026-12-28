# Opening a Rex pane and returning to Bridge

1. Highlight a row, press **Enter** and confirm that its details describe the intended task. **o** follows this highlight even if another row is pinned for Ivy.
2. Note the Bridge session name in Rex’s session picker. Press **o** in the detail view. Bridge can request a switch to a verified local window. A request alone does not confirm what the app displayed.
3. If Bridge shows **Rex picker**, use the displayed host, session and window. On iPad open the Rex session picker, choose the host and session, then the window. Tap the intended pane. If names are shortened or ambiguous, check **e** for the full identifiers before proceeding. Press **r** in Bridge to refresh a changed target.
4. To return, open the Rex session picker again, choose the original host and Bridge session, and select the Bridge pane. **b** returns from detail to the list once Bridge is visible. Bridge never sends a return key to a worker.

## When switching is available

The device must have Rex open, advertise the `session.select` action and permit Remote Control. A client can advertise this action while Remote Control is disabled. Bridge leaves that setting alone.

Bridge checks the local Unix server, the session containing its own block, the foreground Bridge process, focus, and the block owner. It requires one connected app on that session and addresses its full client ID. The destination must have one live terminal observation, the same server, session, window and block IDs, and the same foreground process ID and name. The requested pane must already be focused in its window. Bridge avoids changing shared pane focus or sending worker input.

Other Rex servers require manual navigation. The iPad needs its own connection to the destination server. The Mini’s ability to read laptop metadata does not establish that connection. After a reconnect, client IDs can change. Refresh before trying again. If a request times out, check the app before retrying.

The simulation never switches sessions. After building, run `python3 scripts/check-navigation.py` for a synthetic 46-column walkthrough with a fake Rex executable. The live workspace can still read local Ranger dashboard metadata. This test sends no commands to a real Rex app.
