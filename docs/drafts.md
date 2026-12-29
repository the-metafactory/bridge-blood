# Editable replies with paired Ivy

Open a verified question in a live Bridge pair with **Enter**, press **a** for the questions and choose **i** to request a draft. The question list is private. Pressing **i** makes it available to the paired draft command for five minutes. Tell Ivy “draft it” in the paired pane. Bridge starts no model and never types a message into another terminal.

Ivy offers one answer per question. Review the proposed text in the editor, edit it and press **Enter** to advance. Read the complete unsent reply and check the recipient and current question again before delivery. Approval and delivery remain separate. Only the operator may record manual delivery or approve a submission to a [verified local Codex queue](../README.md#answer-questions-one-at-a-time). Codex persists queued messages. Ivy has no queue command. A changed recipient, question, surrounding context or wording requires fresh review and approval.

While waiting, press **b** to cancel. Press **i** again to request a new ID if the same questions are still current. If the turn changed, discard the old reply and inspect the current turn again. The demo uses built-in answers and never opens a paired draft request.

## Commands for the paired pane

Use only in the same live `BRIDGE_INSTANCE`. These commands are separate from ordinary workload queries.

1. Run `./bridge_blood draft-request` once after the operator asks. A successful JSON response includes `ok`, `requestId`, `targetKey`, `host`, `agent` and the ordered `questions`. Check the exact recipient before drafting. Each request allows a single successful read.
2. Pass a JSON object to `./bridge_blood draft-offer` on standard input using a private pipe. Supply the original request ID and proposed answers. Keep rationale in the paired conversation. The following payload is fictional.

```json
{"requestId":"example-only","answers":["Hold publication for review.","Include the migration guide."]}
```

The command accepts only these two fields and exactly one answer per question, in order. Each answer must be one nonempty line of up to 512 Unicode characters without control characters. The maximum is 12 questions and 32 KiB of UTF-8 JSON. An accepted offer returns `{"ok":true,"state":"editable","sent":false}` and consumes the request. Never infer worker delivery from this response.

Bridge rechecks the selected agent, pane, turn and question context on retrieval and submission. A conflicting pin, cancellation, expiry or changed context prevents acceptance. An invalid offer cannot replace an existing answer. If a connection drops, inspect the editor before requesting another draft.

## Privacy

The socket restricts access to the same operating system user. Other processes under that account can potentially access a live pair. Treat the instance ID, questions and answers as private. Bridge holds drafts in memory and excludes their contents from status, selected, inspect and sleep responses. It never writes draft files. The paired model or terminal may retain conversation or command output according to its own settings. Avoid sensitive material. Never put draft text in command arguments or shell history.

Run `python3 scripts/check-drafts.py` with Blood on the path to test a private build using a synthetic inventory and fake Rex. The walkthrough exercises cancellation, replacement requests, stale context, duplicate submissions, editing and ordinary query privacy.
